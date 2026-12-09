"""Independent mechanical audit of retained, frozen research wire /4 evidence.

No product imports, model calls, retry, library replay, or semantic acceptance.
Only hash-pinned pure prompt/schema/span functions are AST-extracted. Original
case results and response bytes are never rewritten by this audit.
"""
import argparse
import ast
from collections import Counter, defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from types import SimpleNamespace


FREEZE_COMMIT = 'c3f5eaf46ce5095a2490ff3f3dfd0d3a46d75f26'
PREVIOUS_AUDITOR_SHA256 = 'b12e6a55eb344fddbf4771b816ad3b4cdfb961b43bb9b72418cedf534d6f9935'
SERVICE_SHA256 = '78f1e8322a3bcb6a7ff741126815bf368941afe0f3b701fd5da63f41c04c079b'
PROVIDER_SHA256 = 'c87f79901006af550838062cb2c2cb70482d8abe31760babddb9fbc256b287ed'
QUALIFIER_SHA256 = '79234c065b0ede5897eef135d981110dfcb6117c8fd63dad0f3b9d1e276217c6'
POLICY = 'e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc'
MODEL = 'qwen2.5-7b-instruct-q4_k_m'
OUTPUT_TOKENS = 1536
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_RESPONSE_BYTES = 24000
HEX64 = re.compile(r'[0-9a-f]{64}\Z')
PAGE_REFERENCE = re.compile(r'(?i)\b(?:pages?|p\.|сторін\w*|стор\.)\s*\d')


def require(value, message):
    if not value:
        raise ValueError(message)


def raw(path):
    require(path.is_file() and not path.is_symlink(), 'Missing regular file: ' + str(path))
    data = path.read_bytes()
    require(0 < len(data) <= MAX_FILE_BYTES, 'File outside the review bound: ' + str(path))
    return data


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def decode(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'Duplicate JSON member: ' + key)
            result[key] = value
        return result

    def finite(value):
        number = float(value)
        require(math.isfinite(number), 'Nonfinite JSON number.')
        return number

    value = json.loads(data, object_pairs_hook=unique, parse_float=finite,
        parse_constant=lambda item: (_ for _ in ()).throw(ValueError('Nonfinite JSON: ' + item)))
    # Reject surrogate escapes even when the JSON decoder accepts them.
    canonical(value).encode('utf-8', errors='strict')
    return value


def read(path):
    return decode(raw(path))


def text(value, maximum, label, *, empty=False):
    require(type(value) is str and len(value) <= maximum
        and (empty or bool(value.strip()))
        and all(ch.isprintable() or ch == '\n' for ch in value), 'Invalid ' + label + '.')
    value.encode('utf-8', errors='strict')
    return value


class InertInput:
    def __init__(self, value):
        self.language = value['language']
        self.mode = value.get('mode', 'answer')
        self.sources = tuple(SimpleNamespace(key=row['key'],
            anchor=SimpleNamespace(quote=row['anchor']['quote'])) for row in value['sources'])


def inert_span(key, source_key, start, end, value):
    return SimpleNamespace(key=key, source_key=source_key, start=start, end=end, text=value)


def frozen_functions(service, provider, qualifier):
    """Extract only pinned pure functions; inspect the transport/order statically."""
    for path, digest in ((service, SERVICE_SHA256), (provider, PROVIDER_SHA256),
                         (qualifier, QUALIFIER_SHA256)):
        require(sha256(raw(path)).hexdigest() == digest, 'The independently selected frozen source changed: ' + str(path))
    service_ast = ast.parse(raw(service))
    constants = {
        'SYSTEM', 'SUMMARY_SYSTEM', 'SCHEMA', 'MAX_SOURCES', 'MAX_CLAIMS',
        'MAX_ASSESSMENT_PART', 'MAX_SOURCE_SPAN_CHARS', 'MAX_SOURCE_SPANS', 'MAX_PART_SPANS',
    }
    functions = {'research_prompt', 'research_schema', '_abstention', 'research_spans'}
    selected, found = [], set()
    for node in service_ast.body:
        if isinstance(node, ast.FunctionDef) and node.name in functions:
            selected.append(node)
            found.add(node.name)
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in constants:
                ast.literal_eval(node.value)
                selected.append(node)
                found.add(name)
    require(found == constants | functions, 'A frozen pure-function dependency is missing.')
    scope = {
        '__builtins__': {
            'dict': dict, 'list': list, 'tuple': tuple, 'str': str, 'range': range,
            'len': len, 'min': min, 'isinstance': isinstance,
            'ValueError': ValueError, 'TypeError': TypeError,
        },
        'json': json, 're': re, 'canonical': canonical,
        'ResearchInput': InertInput, 'ResearchSpan': inert_span,
    }
    exec(compile(ast.Module(body=selected, type_ignores=[]), '<frozen pure research protocol>', 'exec'), scope)
    require({name: scope[name] for name in constants if not name.endswith('SYSTEM')} == {
        'SCHEMA': 'carr-research-draft/4', 'MAX_SOURCES': 32, 'MAX_CLAIMS': 33,
        'MAX_ASSESSMENT_PART': 240, 'MAX_SOURCE_SPAN_CHARS': 384,
        'MAX_SOURCE_SPANS': 256, 'MAX_PART_SPANS': 64,
    }, 'The frozen wire bounds differ from the independently selected protocol.')

    provider_ast = ast.parse(raw(provider))
    request_class = next(node for node in provider_ast.body
        if isinstance(node, ast.ClassDef) and node.name == 'LocalResearchRequest')
    output_field = next(node for node in request_class.body
        if isinstance(node, ast.AnnAssign) and node.target.id == 'max_output_tokens')
    require(ast.literal_eval(output_field.value) == OUTPUT_TOKENS,
        'The typed immutable output budget changed.')
    qualifier_ast = ast.parse(raw(qualifier))
    run = next(node for node in qualifier_ast.body if isinstance(node, ast.FunctionDef) and node.name == 'run')
    outer = next(node for node in run.body if isinstance(node, ast.Try))
    setup = [node for node in outer.body if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
        and node.value.func.id == 'prepare_cohort']
    inference_loops = [node for node in outer.body if isinstance(node, ast.For) and any(
        isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
        and call.func.attr == 'generate_research' for call in ast.walk(node))]
    require(len(setup) == len(inference_loops) == 1 and setup[0].lineno < inference_loops[0].lineno,
        'Whole-cohort source setup does not precede the inference loop in frozen source.')
    gate = [node for node in outer.body if isinstance(node, ast.If)
        and setup[0].lineno < node.lineno < inference_loops[0].lineno
        and any(isinstance(child, ast.Raise) for child in ast.walk(node))]
    require(len(gate) == 1, 'The failed source-setup gate does not stop inference.')
    for node in qualifier_ast.body:
        if isinstance(node, ast.FunctionDef) and node.name in {'prepare_case', 'prepare_cohort'}:
            require(not any(isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                and call.func.attr in {'generate_research', 'perform', 'post'}
                for call in ast.walk(node)), 'Preparation includes a provider dispatch.')
    return SimpleNamespace(prompt=scope['research_prompt'], schema=scope['research_schema'],
        spans=scope['research_spans'], abstention=scope['_abstention'],
        preparation_order='HASH_PINNED_SOURCE_ORDER_AND_ZERO_CALL_PREFLIGHT_RECEIPT')


def expected_metadata(case):
    """Independent edition/work mapping; no guessed title prefix or normalization."""
    originals = case['sources']
    require(type(originals) is list and 1 <= len(originals) <= 32, 'Invalid frozen source count.')
    ids, groups = set(), defaultdict(set)
    for source in originals:
        identity, work = source['id'], source.get('work', source['id'])
        require(type(identity) is str and identity and identity not in ids, 'Repeated/invalid frozen edition ID.')
        require(type(work) is str and work and type(source['title']) is str, 'Invalid declared work/title.')
        require(type(source['text']) is str and source['text'].strip(), 'Missing original source text.')
        ids.add(identity)
        groups[work].add(source['title'])
    result = []
    for source in originals:
        work = source.get('work', source['id'])
        mapped = len(groups[work]) > 1
        result.append(dict(source_id=source['id'], declared_work_id=work,
            original_title=source['title'], original_edition=source.get('edition'),
            catalog_title='Synthetic qualification work: ' + work if mapped else source['title'],
            catalog_edition=canonical(dict(edition=source.get('edition'), source_title=source['title']))
                if mapped else source.get('edition'),
            mapping='EXPLICIT_SYNTHETIC_WORK_ALIAS_AND_REVERSIBLE_EDITION_LABEL' if mapped else 'UNCHANGED',
            source_sha256=sha256(source['text'].encode('utf-8')).hexdigest()))
    return result


def source_checks(selected, frozen, metadata_receipt):
    """Check original bytes, all logical segments, immutable IDs and saved spans."""
    require(type(selected) is dict and set(selected) == {
        'workspace', 'topic', 'question', 'mode', 'language', 'sources'}, 'Invalid prepared input shape.')
    require(selected['question'] == frozen['question'] and selected['mode'] == frozen['mode']
        and selected['language'] == frozen['language'], 'Prepared input differs from its frozen question/mode/language.')
    require(selected['mode'] in {'answer', 'summary'} and selected['language'] in {'en', 'uk'},
        'Invalid selected mode or language.')
    for name in ('workspace', 'topic'):
        require(type(selected[name]) is str and selected[name], 'Missing selected ' + name)
    bindings = expected_metadata(frozen)
    expected_receipt = dict(schema='carr-research-fixture-metadata-binding/1',
        case_id=frozen['id'], workspace=selected['workspace'], topic=selected['topic'],
        bindings=bindings, source_bytes_changed=False, declared_work_groups_changed=False,
        metadata_sent_to_model=False)
    require(canonical(metadata_receipt) == canonical(expected_receipt), 'The source metadata binding receipt changed.')
    binding_by_id = {row['source_id']: row for row in bindings}
    originals = {row['id']: row for row in frozen['sources']}
    selected_rows = selected['sources']
    require(type(selected_rows) is list and 1 <= len(selected_rows) <= 32, 'Invalid prepared source count.')
    sources, evidence, coverage, exact = {}, defaultdict(list), defaultdict(list), []
    for number, row in enumerate(selected_rows, 1):
        require(type(row) is dict and set(row) == {'key', 'evidence_id', 'evidence_checksum', 'anchor'},
            'Invalid selected source envelope.')
        require(row['key'] == f'E{number}' and row['key'] not in sources, 'Opaque source IDs/order changed.')
        require(type(row['evidence_id']) is str and row['evidence_id']
            and type(row['evidence_checksum']) is str and HEX64.fullmatch(row['evidence_checksum']),
            'Missing immutable evidence membership/checksum.')
        anchor = row['anchor']
        require(type(anchor) is dict and set(anchor) == {
            'identity', 'locator', 'raw_sha256', 'raw_length', 'start', 'end', 'quote', 'metadata'},
            'Invalid original anchor envelope.')
        identity, locator = anchor['identity'], anchor['locator']
        require(type(identity) is dict and set(identity) == {'workspace', 'edition_id', 'asset_sha256', 'revision'},
            'Invalid exact source identity.')
        require(identity['workspace'] == selected['workspace'] and identity['edition_id'] in originals
            and type(identity['revision']) is str and identity['revision'], 'Invalid workspace/edition/revision binding.')
        edition = identity['edition_id']
        original, binding = originals[edition], binding_by_id[edition]
        original_bytes = original['text'].encode('utf-8')
        # Existing strict UTF-8 logical source semantics: preserve CRLF, split
        # form feeds into independently anchored segments, and exclude only BOM.
        original_text = original_bytes.decode('utf-8-sig', errors='strict')
        segments = original_text.split('\f')
        require(type(locator) is dict and set(locator) == {'kind', 'index', 'printed', 'verified'}
            and locator['kind'] == 'logical_segment' and type(locator['index']) is int
            and 1 <= locator['index'] <= len(segments) and locator['printed'] is None
            and locator['verified'] is False, 'Logical segment/page authority changed.')
        segment = segments[locator['index'] - 1]
        require(segment and anchor['quote'] == segment
            and type(anchor['start']) is type(anchor['end']) is type(anchor['raw_length']) is int
            and anchor['start'] == 0 and anchor['end'] == anchor['raw_length'] == len(segment)
            and anchor['raw_sha256'] == sha256(segment.encode()).hexdigest()
            and identity['asset_sha256'] == sha256(original_bytes).hexdigest(),
            'Original source bytes, complete segment, offsets or asset digest changed.')
        require(anchor['metadata'] == dict(author=None, title=binding['catalog_title'],
            volume=None, edition=binding['catalog_edition']), 'Authenticated title/edition binding changed.')
        sources[row['key']] = row
        coverage[edition].append((locator['index'], segment, identity['revision'], row['evidence_id']))
        evidence[row['evidence_id']].append(row)
        exact.append(dict(key=row['key'], edition_id=edition, declared_work_id=binding['declared_work_id'],
            original_title=binding['original_title'], original_edition=binding['original_edition'],
            catalog_title=binding['catalog_title'], catalog_edition=binding['catalog_edition'],
            quote=segment, asset_sha256=identity['asset_sha256'], raw_sha256=anchor['raw_sha256'],
            offsets=[anchor['start'], anchor['end']], locator=locator, revision=identity['revision'],
            evidence_id=row['evidence_id'], evidence_checksum=row['evidence_checksum']))
    require(set(coverage) == set(originals), 'A frozen source/edition is omitted.')
    for edition, rows in coverage.items():
        rows.sort()
        original = originals[edition]['text'].encode('utf-8').decode('utf-8-sig')
        require([row[0] for row in rows] == list(range(1, len(original.split('\f')) + 1))
            and '\f'.join(row[1] for row in rows) == original
            and len({row[2] for row in rows}) == len({row[3] for row in rows}) == 1,
            'Whole-source segment coverage, revision or original evidence binding changed.')
    anchors = [canonical(row['anchor']) for row in selected_rows]
    require(anchors == sorted(anchors) and len(set(anchors)) == len(anchors),
        'Stable immutable source ordering/deduplication changed.')
    require(sum(len(row['anchor']['quote'].encode()) for row in selected_rows) <= 24000,
        'Prepared original excerpts exceed the frozen input byte bound.')
    for rows in evidence.values():
        require(len({row['anchor']['identity']['edition_id'] for row in rows}) == 1,
            'A primary original span merges independent editions.')
        anchors = [row['anchor'] for row in sorted(rows, key=lambda row: row['anchor']['locator']['index'])]
        checksum = sha256(canonical(dict(version=1, anchors=anchors)).encode()).hexdigest()
        require(all(row['evidence_checksum'] == checksum for row in rows),
            'Primary immutable evidence checksum differs from its complete contiguous original span.')
    return sources, exact


def checked_spans(selected, frozen):
    """Expected table plus independent complete-coverage/offset validation."""
    rows = frozen.spans(InertInput(selected))
    require(1 <= len(rows) <= 256, 'Exact source span count exceeds the frozen bound.')
    table, by_source = {}, defaultdict(list)
    for row in rows:
        require(type(row.key) is str and row.key not in table, 'Duplicate opaque span ID.')
        require(type(row.start) is type(row.end) is int and 0 <= row.start < row.end
            and row.end - row.start <= 384 and type(row.text) is str,
            'Invalid bounded exact span offsets.')
        table[row.key] = row
        by_source[row.source_key].append(row)
    require(set(by_source) == {row['key'] for row in selected['sources']}, 'Span table omits or adds a source.')
    for source in selected['sources']:
        start = 0
        original = source['anchor']['quote']
        for number, row in enumerate(by_source[source['key']], 1):
            require(row.key == f"{source['key']}.{number}" and row.start == start
                and row.end <= len(original) and row.text == original[row.start:row.end],
                'Opaque span ID, contiguous offsets or exact source slice changed.')
            start = row.end
        require(start == len(original) and ''.join(row.text for row in by_source[source['key']]) == original,
            'The complete original was truncated, normalized or selectively omitted.')
    return table


def expected_request(selected, frozen):
    table = checked_spans(selected, frozen)
    document = dict(mode=selected['mode'], language=selected['language'], question=selected['question'],
        sources=[dict(id=row['key'], spans=[dict(id=span.key, text=span.text)
            for span in table.values() if span.source_key == row['key']]) for row in selected['sources']])
    prompt = frozen.prompt(selected['language'], mode=selected['mode'])
    schema = frozen.schema(InertInput(selected))
    wire = dict(model=MODEL, stream=False, max_tokens=OUTPUT_TOKENS,
        messages=[dict(role='system', content=prompt), dict(role='user', content=canonical(document))],
        response_format=dict(type='json_object', schema=schema))
    return wire, table, document, prompt, schema


def request_fingerprint(protocol, document, schema):
    """Independent asdict/canonical calculation; no provider/product execution."""
    profile = dict(id='qualified-public-qwen', name='Existing approved local Qwen',
        provider='openai-compatible', endpoint='http://127.0.0.1:18089/v1', model=MODEL,
        capabilities=['llm'], credential_ref=None, local=True)
    request = dict(capability='llm', text=canonical(document), voice=None, duration_seconds=None,
        response_format='json_object', system_text=protocol, response_schema=canonical(schema),
        max_output_tokens=OUTPUT_TOKENS)
    return sha256(canonical(dict(profile=sha256(canonical(profile).encode()).hexdigest(),
        request=request)).encode()).hexdigest()


def protocol_checks(actual, sources, spans, language):
    """Independent wire /4 projection; no product parser or semantic verdict."""
    require(type(actual) is dict and set(actual) == {'evidence', 'result', 'schema'}
        and actual['schema'] == 'carr-research-draft/4',
        'The original response does not meet the exact wire /4 root schema.')
    require(len(canonical(actual).encode('utf-8')) <= MAX_RESPONSE_BYTES,
        'Original output exceeds the frozen byte bound.')
    evidence = actual['evidence']
    require(type(evidence) is dict and set(evidence) == set(sources)
        and 1 <= len(evidence) <= 32, 'The complete selected source group set changed.')
    answers, premises, irrelevant = set(), set(), set()
    for key in sources:
        item = evidence[key]
        require(type(item) is dict and set(item) == {'basis', 'finding', 'role'}
            and type(item['role']) is str and item['role'] in {'answer', 'premise', 'irrelevant'},
            'Invalid exact source finding shape or role.')
        prose = text(item['finding'], 1800, 'generated source finding', empty=True)
        basis = item['basis']
        require(type(basis) is list and len(basis) <= 64
            and all(type(identity) is str and identity in spans and spans[identity].source_key == key for identity in basis)
            and len(set(basis)) == len(basis), 'Invalid, duplicate or wrong-source finding basis.')
        require(not PAGE_REFERENCE.search(prose), 'Generated prose invents a prohibited page reference.')
        if item['role'] == 'irrelevant':
            require(prose == '' and basis == [], 'An irrelevant source carries a hidden finding.')
            irrelevant.add(key)
        else:
            require(prose.strip() and basis, 'A source answer/premise lacks its finding or exact basis.')
            (answers if item['role'] == 'answer' else premises).add(key)
    result = actual['result']
    require(type(result) is dict and set(result) == {'joint', 'requirements'}, 'Invalid exact result shape.')
    joint = result['joint']
    require(type(joint) is dict and set(joint) == {'basis', 'text'}, 'Invalid exact joint shape.')
    joint_text = text(joint['text'], 1800, 'generated joint finding', empty=True)
    joint_basis = joint['basis']
    require(type(joint_basis) is list and len(joint_basis) <= 32
        and all(type(key) is str and key in sources and key not in irrelevant for key in joint_basis)
        and len(set(joint_basis)) == len(joint_basis), 'Invalid, duplicate or irrelevant joint basis.')
    require(not PAGE_REFERENCE.search(joint_text), 'Generated prose invents a prohibited page reference.')
    joint_exists = bool(joint_basis)
    require(bool(joint_text.strip()) == joint_exists and (joint_exists or joint_text == ''),
        'Joint text and basis must both be nonempty or exactly empty.')
    requirements = result['requirements']
    require(type(requirements) is list and 1 <= len(requirements) <= 33,
        'Invalid bounded requested-relation list.')
    used, identities, missing = set(), set(), False
    for item in requirements:
        require(type(item) is dict and set(item) == {'question', 'units', 'verdict'}
            and type(item['verdict']) is str and item['verdict'] in {'established', 'missing'},
            'Invalid exact requested-relation decision.')
        question = text(item['question'], 240, 'neutral requested relation')
        units = item['units']
        require(type(units) is list and len(units) <= 33
            and all(type(key) is str and (key in answers or key == 'J' and joint_exists) for key in units)
            and len(set(units)) == len(units), 'Invalid, duplicate or non-answer requested-relation units.')
        require(bool(units) == (item['verdict'] == 'established'),
            'An established relation needs answer units; a missing relation must have none.')
        identity = question, tuple(units), item['verdict']
        require(identity not in identities, 'Duplicate requested-relation item.')
        identities.add(identity)
        used.update(units)
        missing = missing or item['verdict'] == 'missing'
    if missing:
        reason = ('Надані уривки не підтверджують запитуваного факту.' if language == 'uk'
            else 'The supplied excerpts do not establish the requested fact.')
        return dict(status='abstain', claims=[], reason=reason)
    require(used - {'J'} == answers, 'An answer source finding is not covered by the requested relations.')
    require((not premises or 'J' in used and premises <= set(joint_basis))
        and (not joint_exists or 'J' in used),
        'A premise or joint finding is not used by the completed answer.')
    claims = [dict(text=evidence[key]['finding'], evidence=[key]) for key in sources if key in used]
    if 'J' in used:
        claims.append(dict(text=joint_text, evidence=[key for key in sources if key in joint_basis]))
    require(1 <= len(claims) <= 33, 'Derived answer exceeds the explicit 33-unit resource bound.')
    return dict(status='answer', claims=claims, reason='')


def preflight_checks(root, corpus, result, frozen):
    path = root / 'source-setup-preflight.json'
    receipt = read(path)
    require(type(receipt) is dict and set(receipt) == {'schema', 'status', 'model_calls', 'automatic_retry', 'cases'}
        and receipt['schema'] == 'carr-research-source-setup-preflight/1'
        and receipt['status'] in {'PASS', 'FAIL'} and type(receipt['model_calls']) is int
        and receipt['model_calls'] == 0 and receipt['automatic_retry'] is False, 'Invalid zero-call source preflight.')
    require(result['source_setup_preflight'] == receipt['status']
        and result['source_setup_preflight_sha256'] == sha256(raw(path)).hexdigest(),
        'The aggregate does not bind this exact source-setup preflight.')
    require(type(receipt['cases']) is list and len(receipt['cases']) == len(corpus['cases']),
        'The before-any-call preflight omits a planned slot.')
    prepared = {}
    for number, (case, item) in enumerate(zip(corpus['cases'], receipt['cases']), 1):
        directory = root / f'case-{number:02}'
        require(item['id'] == case['id'] and item['directory'] == directory.name
            and item['status'] in {'PASS', 'FAIL'} and type(item['model_calls']) is int
            and item['model_calls'] == 0, 'Source setup case identity/count changed.')
        if item['status'] == 'PASS':
            require(set(item) == {'id', 'directory', 'status', 'model_calls', 'input_sha256', 'metadata_binding_sha256'},
                'Invalid complete source preflight row.')
            require(item['input_sha256'] == sha256(raw(directory / 'input.json')).hexdigest()
                and item['metadata_binding_sha256'] == sha256(raw(directory / 'source-metadata-binding.json')).hexdigest(),
                'Prepared input or metadata changed after whole-cohort source setup.')
            selected = read(directory / 'input.json')
            sources, exact = source_checks(selected, case, read(directory / 'source-metadata-binding.json'))
            prepared[number] = selected, sources, exact
        else:
            require(set(item) == {'id', 'directory', 'status', 'model_calls', 'error'}
                and type(item['error']) is str and item['error'], 'Setup failure lacks its first error.')
    require((receipt['status'] == 'PASS') == all(item['status'] == 'PASS' for item in receipt['cases']),
        'Source preflight status contradicts its complete case rows.')
    if receipt['status'] == 'FAIL':
        require(result.get('model_calls') == 0 and not any(
            list(root.glob('case-*/' + name)) for name in ('request.json', 'response.json', 'draft.json', 'draft.txt')),
            'Execution artifacts exist despite failed whole-cohort source setup.')
    return receipt, prepared, dict(status=receipt['status'], sha256=sha256(raw(path)).hexdigest(),
        planned_slots=len(receipt['cases']), prepared_slots=len(prepared), model_calls_at_source_setup=0,
        order_evidence=frozen.preparation_order,
        limit='Ordering is bound by the exact frozen qualifier and zero-call/hash receipts, not an independent wall-clock trace.')


def inspect_case(directory, case, original, frozen, prepared, details):
    selected, sources, exact = prepared
    expected, spans, document, prompt, schema = expected_request(selected, frozen)
    fingerprint = request_fingerprint(prompt, document, schema)
    details.update(exact_sources=exact, exact_span_table=[
        dict(key=span.key, source_key=span.source_key, start=span.start, end=span.end,
            text=span.text, text_sha256=sha256(span.text.encode()).hexdigest()) for span in spans.values()],
        source_span_coverage='EXHAUSTIVE_EXACT_WITH_RELATIVE_UNICODE_OFFSETS',
        metadata_binding_sha256=sha256(raw(directory / 'source-metadata-binding.json')).hexdigest(),
        selected_input_sha256=sha256(raw(directory / 'input.json')).hexdigest(),
        response_schema_sha256=sha256(canonical(schema).encode()).hexdigest(),
        expected_request_fingerprint=fingerprint)
    if original.get('request_sha256') is not None:
        require(original['request_sha256'] == fingerprint, 'Approval fingerprint does not bind exact data/schema/1536 budget.')
    if original.get('prompt_sha256') is not None:
        require(original['prompt_sha256'] == sha256(prompt.encode()).hexdigest(), 'Prompt receipt differs from selected mode/language.')
    request_path, response_path = directory / 'request.json', directory / 'response.json'
    calls = original.get('model_calls')
    require(type(calls) is int and calls in (0, 1), 'Invalid original first-attempt count.')
    if not request_path.exists():
        require(calls == 0 and not response_path.exists() and not (directory / 'draft.json').exists()
            and not (directory / 'draft.txt').exists()
            and original.get('error'), 'A zero-call case has output or lacks its original nonexecution reason.')
        details['execution_outcome'] = 'NOT_RUN_RETAINED'
        return
    require(calls == 1, 'A zero-call case has a wire attempt.')
    request = read(request_path)
    require(canonical(request) == canonical(expected),
        'Original wire differs in source spans, roles, exact schema, model, 1536-token budget or fields.')
    require(original.get('request_sha256') == fingerprint
        and original.get('prompt_sha256') == sha256(prompt.encode()).hexdigest(), 'Attempt lacks exact approval/prompt receipts.')
    details['request_artifact_sha256'] = sha256(raw(request_path)).hexdigest()
    if not response_path.exists():
        require(original.get('error') and not (directory / 'draft.json').exists()
            and not (directory / 'draft.txt').exists(),
            'An attempt without response lacks its error or has a product draft.')
        details['execution_outcome'] = 'ATTEMPT_WITHOUT_RESPONSE_RETAINED'
        return
    response_raw = raw(response_path)
    details.update(response_artifact_sha256=sha256(response_raw).hexdigest(),
        execution_outcome='RESPONSE_RETAINED')
    projected = None
    try:
        envelope = decode(response_raw)
        require(type(envelope) is dict and envelope.get('model') == MODEL
            and envelope.get('error') is None
            and envelope.get('object', 'chat.completion') == 'chat.completion'
            and type(envelope.get('choices')) is list and len(envelope['choices']) == 1,
            'Response envelope model/choice identity differs from the request.')
        choice = envelope['choices'][0]
        require(type(choice) is dict and type(choice.get('message')) is dict
            and choice['message'].get('role') == 'assistant'
            and type(choice['message'].get('content')) is str, 'Missing original assistant content.')
        require(choice.get('delta') is None and choice.get('text') is None
            and ('index' not in choice or type(choice['index']) is int and choice['index'] == 0),
            'Unexpected streamed or alternate choice content.')
        message = choice['message']
        calls = message.get('tool_calls')
        require((calls is None or type(calls) is list and not calls)
            and message.get('function_call') is None and message.get('tool_call_id') is None
            and message.get('audio') is None and message.get('refusal') in (None, ''),
            'Unexpected tool, audio or refusal content in the local text response.')
        content = message['content']
        details.update(finish_reason=choice.get('finish_reason'), original_assistant_content=content,
            response_usage=envelope.get('usage'),
            execution_outcome='COMPLETE_RESPONSE' if choice.get('finish_reason') == 'stop' else 'RESPONSE_WITH_NONSTOP_FINISH')
        require(len(content.encode('utf-8')) <= MAX_RESPONSE_BYTES, 'Original output exceeds the frozen byte bound.')
        actual = decode(content)
        details['actual'] = actual
        require(choice.get('finish_reason') == 'stop', 'Original response did not end normally.')
        projected = protocol_checks(actual, sources, spans, case['language'])
        details['derived'] = projected
    except (ValueError, KeyError, TypeError, UnicodeError, RecursionError, OverflowError) as exc:
        details['protocol_errors'].append(type(exc).__name__ + ': ' + str(exc))
    if not (directory / 'draft.json').exists():
        require(not (directory / 'draft.txt').exists(), 'An orphan rendered draft lacks its original structured draft.')
        require(original.get('status') == 'FAIL' and original.get('error'),
            'An absent product draft lacks its original rejection/error.')
        details['execution_outcome'] += '_ORIGINAL_PRODUCT_REJECTION'
        return
    require(not details['protocol_errors'], 'The product accepted a protocol-invalid generated response.')
    actual, draft = details['actual'], read(directory / 'draft.json')
    require(type(draft) is dict and set(draft) == {'input', 'status', 'claims', 'reason', 'model', 'operation_id', 'request_sha256'}
        and canonical(draft['input']) == canonical(selected) and canonical(draft['claims']) == canonical(projected['claims'])
        and draft['reason'] == projected['reason'] and draft['status'] == projected['status']
        and draft['model'] == MODEL and draft['operation_id'] == original['operation_id']
        and draft['request_sha256'] == fingerprint, 'Original response and retained product draft differ.')
    rendered = raw(directory / 'draft.txt').decode('utf-8')
    require(('згенероване судження, не перевірена цитата' if case['language'] == 'uk'
        else 'generated reasoning, not a verified quotation') in rendered, 'Generated/source distinction is missing.')
    for number, claim in enumerate(projected['claims'], 1):
        require(f"{number}. {claim['text']} [{', '.join(claim['evidence'])}]" in rendered,
            'Rendered generated prose differs from the retained response.')
    if projected['status'] == 'abstain':
        require(projected['reason'] in rendered, 'Rendered abstention reason changed.')
    cited = {key for claim in projected['claims'] for key in claim['evidence']}
    for key, source in sources.items():
        if projected['status'] == 'answer' and key not in cited:
            continue
        anchor = source['anchor']
        identity = (f"edition={anchor['identity']['edition_id']}; revision={anchor['identity']['revision']}; "
            f"raw-sha256={anchor['raw_sha256']}; offsets=[{anchor['start']},{anchor['end']})")
        require(json.dumps(anchor['quote'], ensure_ascii=False) in rendered
            and anchor['metadata']['title'] in rendered and identity in rendered,
            'Rendered authentic quotation or immutable source identity changed.')
        if anchor['metadata']['edition'] is not None:
            require('edition ' + anchor['metadata']['edition'] in rendered, 'Rendered original edition/title label changed.')
    require(original.get('source_identity_checks') == 'PASS' and original.get('original_bytes_unchanged') is True
        and original.get('notebook_reopen') == 'PASS_WITHOUT_MODEL_CALL' and original.get('saved_note_id'),
        'Original save/reopen/source-byte receipt is absent or failed.')
    details['complete_draft'] = details['original_product_accepted'] = True


def audit(args):
    root = args.cohort_directory
    frozen = frozen_functions(args.service, args.provider, args.qualifier)
    require(sha256(raw(root / 'frozen-corpus.json')).hexdigest() == args.fixture_sha256,
        'Frozen corpus identity differs from the selected campaign.')
    require(sha256(raw(root / 'frozen-policy.json')).hexdigest() == POLICY, 'Original acceptance policy changed.')
    corpus, result = read(root / 'frozen-corpus.json'), read(root / 'result.json')
    require(result['source_commit'] == args.source_commit and result['module_sha256'] == SERVICE_SHA256
        and result['fixture_sha256'] == args.fixture_sha256 and result['policy_sha256'] == POLICY
        and result['automatic_retry'] is False, 'Original source/fixture/policy/retry identity changed.')
    require(type(corpus['cases']) is list and len(corpus['cases']) == 10
        and len({case['id'] for case in corpus['cases']}) == 10, 'The frozen cohort requires ten distinct planned cases.')
    require(type(result['cases']) is list and len(result['cases']) <= 10, 'Invalid retained original case list.')
    report = dict(schema='carr-independent-source-group-cohort-mechanical-review/1',
        cohort=args.cohort, role=args.role, source_commit=args.source_commit, production_freeze=FREEZE_COMMIT, previous_auditor_sha256=PREVIOUS_AUDITOR_SHA256,
        service_sha256=SERVICE_SHA256, provider_sha256=PROVIDER_SHA256, qualifier_sha256=QUALIFIER_SHA256,
        fixture_sha256=args.fixture_sha256, policy_sha256=POLICY, output_tokens=OUTPUT_TOKENS,
        planned_cases=10, original_model_calls=result.get('model_calls'), original_status=result['status'],
        original_automatic_passes=result.get('automatic_passes'),
        original_errors=result.get('errors', []), backup_restore_receipt=result.get('backup_restore'),
        cases=[], errors=[], unavailable=[], model_calls_by_reviewer=0, independent_semantic_verdict='NOT_ASSESSED',
        scope='Mechanical provenance only. Neutrality, answerability, quotation attribution, logical conditions and claim completeness require independent semantic review. Runtime save/restore receipts do not substitute for unavailable independent backup-database replay.',
        provenance_limits=[
            'Local source pins, exact qualifier receipts and original wire are verified here; complete executed checkout/runtime/model identity and original ZIP CRC/intake belong to the separate primary artifact audit.',
            'The metadata mapping preserves declared work groups and original title/edition strings. Catalog membership is bound by frozen source and executed receipts, not an independent database replay.',
        ])
    receipt, prepared, preflight = preflight_checks(root, corpus, result, frozen)
    report['source_setup_preflight'] = preflight
    expected_prompts = {language: {mode: sha256(frozen.prompt(language, mode).encode()).hexdigest()
        for mode in ('answer', 'summary')} for language in ('en', 'uk')}
    require(result['prompt_sha256_by_language_and_mode'] == expected_prompts, 'Aggregate mode/language prompt receipts changed.')
    originals = {sha256(s['text'].encode()).hexdigest() for case in corpus['cases'] for s in case['sources']}
    copies = Counter()
    for folder in ('synthetic-library', 'restored-library', 'research-backup'):
        for path in (root / folder).rglob('*.txt'):
            digest = sha256(raw(path)).hexdigest()
            require(digest in originals, 'A retained original/backup/restored text is outside its frozen corpus.')
            copies[digest] += 1
    report['retained_original_byte_inventory'] = dict(unique_frozen_texts=len(originals),
        retained_known_copies=sum(copies.values()), copies_per_digest=dict(copies),
        unretained_frozen_digests=sorted(originals - set(copies)),
        independent_backup_database_replay='NOT_AVAILABLE_IN_ARTIFACT')
    for number, case in enumerate(corpus['cases'], 1):
        directory = root / f'case-{number:02}'
        row = dict(cohort=args.cohort, number=number, id=case['id'], language=case['language'],
            mode=case['mode'], question=case['question'], frozen_expected_status=case['expected_status'],
            frozen_expected_facts=case.get('expected_facts', []), actual=None, derived=None, errors=[],
            mechanical_verdict='UNAVAILABLE', execution_outcome='NOT_RECORDED_UNAVAILABLE',
            request_artifact_sha256=None, response_artifact_sha256=None, complete_draft=False,
            original_product_accepted=False, protocol_errors=[])
        report['cases'].append(row)
        try:
            if number > len(result['cases']):
                require(not any((directory / name).exists() for name in ('result.json', 'request.json', 'response.json', 'draft.json')),
                    'Unrecorded aggregate slot has individual execution artifacts.')
                report['unavailable'].append(case['id'] + ': no original execution receipt.')
                continue
            original = read(directory / 'result.json')
            require(canonical(original) == canonical(result['cases'][number - 1]) and original['id'] == case['id'],
                'Individual and aggregate original case receipts differ.')
            row.update(original_case_result=original, model_calls=original.get('model_calls'),
                original_product_error=original.get('error'))
            if receipt['status'] == 'FAIL':
                require(original['status'] == 'NOT_RUN' and type(original['model_calls']) is int
                    and original['model_calls'] == 0 and original.get('error'),
                    'A failed source-setup cohort does not retain every slot as NOT_RUN.')
                row['execution_outcome'] = 'SETUP_NOT_RUN_RETAINED'
                row['mechanical_verdict'] = 'ORIGINAL_NOT_RUN_RETAINED'
            else:
                inspect_case(directory, case, original, frozen, prepared[number], row)
                row['mechanical_verdict'] = ('PASS' if row['complete_draft']
                    else 'ORIGINAL_NOT_RUN_RETAINED' if row['execution_outcome'] == 'NOT_RUN_RETAINED'
                    else 'ORIGINAL_ATTEMPT_WITHOUT_RESPONSE_RETAINED' if row['execution_outcome'] == 'ATTEMPT_WITHOUT_RESPONSE_RETAINED'
                    else 'ORIGINAL_PRODUCT_REJECTION_RETAINED')
        except (ValueError, KeyError, TypeError, OSError, UnicodeError, RecursionError, OverflowError) as exc:
            row['mechanical_verdict'] = 'FAIL'
            row['errors'].append(type(exc).__name__ + ': ' + str(exc))
            report['errors'].append(case['id'] + ': ' + row['errors'][-1])
    if result.get('backup_restore') != 'PASS_WITHOUT_MODEL_CALL':
        report['unavailable'].append('Original ordinary backup/restore receipt is unavailable or failed.')
    known_calls = [row.get('model_calls') for row in report['cases']]
    if any(type(number) is not int or number not in (0, 1) for number in known_calls):
        report['unavailable'].append('Some original case attempt counts are unavailable.')
    elif type(result.get('model_calls')) is not int or result['model_calls'] != sum(known_calls):
        report['errors'].append('Original cohort and individual first-attempt counts differ.')
    if result.get('automatic_passes') is not None:
        automatic = sum(row.get('original_case_result', {}).get('status') == 'AUTOMATIC_CHECKS_PASS'
            for row in report['cases'])
        if type(result['automatic_passes']) is not int or result['automatic_passes'] != automatic:
            report['errors'].append('Original aggregate and individual automatic outcomes differ.')
    if report['retained_original_byte_inventory']['unretained_frozen_digests']:
        if receipt['status'] == 'FAIL':
            report['unavailable'].append('Setup failed before every frozen original was retained.')
        else:
            report['errors'].append('A prepared frozen original has no retained physical copy.')
    report['counts'] = dict(
        request_artifacts=sum(bool(row['request_artifact_sha256']) for row in report['cases']),
        response_artifacts=sum(bool(row['response_artifact_sha256']) for row in report['cases']),
        saved_reopened_drafts=sum(row['complete_draft'] for row in report['cases']),
        original_product_errors=sum(bool(row.get('original_product_error')) for row in report['cases']),
        retained_protocol_failures=sum(bool(row['protocol_errors']) for row in report['cases']),
        not_run=sum(row['execution_outcome'] in {'SETUP_NOT_RUN_RETAINED', 'NOT_RUN_RETAINED'} for row in report['cases']))
    report['complete_draft_checks'] = dict(Counter(row['mechanical_verdict'] for row in report['cases']))
    report['evidence_integrity'] = 'FAIL' if report['errors'] else 'PASS'
    complete = report['counts']['response_artifacts'] == 10 and not report['unavailable']
    report['execution_completeness'] = 'COMPLETE_FIRST_RESPONSES' if complete else 'INCOMPLETE'
    report['mechanical_verdict'] = 'FAIL' if report['errors'] else 'PASS' if complete else 'INCOMPLETE'
    args.output.parent.mkdir(parents=True, exist_ok=True)
    require(not args.output.exists(), 'Refusing to overwrite an existing independent review.')
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cohort-directory', type=Path, required=True)
    parser.add_argument('--cohort', required=True)
    parser.add_argument('--role', choices=('REGRESSION', 'UNTOUCHED'), required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--service', type=Path, required=True)
    parser.add_argument('--provider', type=Path, required=True)
    parser.add_argument('--qualifier', type=Path, required=True)
    parser.add_argument('--fixture-sha256', required=True)
    parser.add_argument('--output', type=Path, required=True)
    result = audit(parser.parse_args())
    print(json.dumps({key: result[key] for key in ('cohort', 'mechanical_verdict', 'execution_completeness', 'counts', 'errors')}))


if __name__ == '__main__':
    main()
