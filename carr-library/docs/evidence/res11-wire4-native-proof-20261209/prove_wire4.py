"""Pinned native grammar controls for frozen wire/4; no corpus or model calls."""
import argparse
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import jsonschema

FREEZE = 'a26b7887611bc7c56df898ca7ec881c2ed048d55'
UPSTREAM = '4762ad7316dcdec20016ab5985fb46a27902204d'
SOURCE = 'carr-library/src/carr_library/research/local_answers.py'
SOURCE_SHA256 = '4ffadb52d8f9aa33111e241b09f002d98e2cb9c046c0c03c2c6c4b13aff12e85'


def main():
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument('--repository', type=Path, default=Path(__file__).resolve().parents[4])
    options.add_argument('--upstream', type=Path, required=True)
    options.add_argument('--native-helper', type=Path, required=True)
    options.add_argument('--report', type=Path, required=True)
    args = options.parse_args()
    repo = args.repository.resolve(strict=True)
    upstream = args.upstream.resolve(strict=True)
    helper = args.native_helper.resolve(strict=True)

    def git(*arguments, cwd=repo):
        return subprocess.check_output(['git', *arguments], cwd=cwd, text=True).strip()

    assert git('rev-parse', 'HEAD:carr-library/src') == git('rev-parse', FREEZE + ':carr-library/src')
    assert git('diff', '--name-only', 'HEAD', '--', 'carr-library/src') == ''
    assert sha256((repo / SOURCE).read_bytes()).hexdigest() == SOURCE_SHA256
    assert git('rev-parse', 'HEAD', cwd=upstream) == UPSTREAM
    assert git('status', '--short', cwd=upstream) == ''
    sys.path[:0] = [str(repo / 'carr-library/src'), str(repo / 'carr-library')]
    from carr_library.application import LibraryApp
    from carr_library.assistant.models import canonical
    from carr_library.providers import MAX_LOCAL_RESEARCH_SCHEMA
    from carr_library.research import local_answers as module
    assert Path(module.__file__).resolve() == (repo / SOURCE).resolve()
    assert module.SCHEMA == 'carr-research-draft/4'
    assert module.MAX_CLAIMS == 8 and module.MAX_SOURCES == 32
    assert MAX_LOCAL_RESEARCH_SCHEMA == 64 * 1024
    results = []

    def item(index, sufficient, refs):
        return dict(requirement=f'Which synthetic component {index}?',
                    evidence=deepcopy(refs), sufficient=sufficient)

    def document(selected, status, flags, refs):
        assessed = [item(index, flag, refs) for index, flag in enumerate(flags, 1)]
        assessment = (dict(parts=assessed, missing=None) if status == 'answer' else
                      dict(parts=assessed[:-1], missing=assessed[-1] if assessed else None))
        claims = ([] if status == 'abstain' else [dict(text='Synthetic structural probe.',
            evidence=list(dict.fromkeys(ref['source_id'] for ref in refs)),
            covers=list(range(1, min(len(assessed), module.MAX_CLAIMS) + 1)) or [1])])
        return dict(assessment=assessment, schema=module.SCHEMA, status=status,
                    reason='' if status == 'answer' else module._abstention(selected.language),
                    claims=claims)

    def case(name, value, native, parser=None):
        return dict(id=name, document=value, expected_native=native,
                    expected_parser=native if parser is None else parser)

    def evaluate(name, selected, cases):
        schema = module.research_schema(selected)
        jsonschema.Draft202012Validator.check_schema(schema)
        validator = jsonschema.Draft202012Validator(schema)
        for row in cases:
            assert validator.is_valid(row['document']) == row['expected_native'], row['id']
            try:
                module._parse(canonical(row['document']), selected)
                accepted = True
            except ValueError:
                accepted = False
            assert accepted == row['expected_parser'], (row['id'], 'parser', accepted)
        wire = dict(schema=schema, cases=[dict(id=row['id'], text=canonical(row['document']))
                                        for row in cases])
        raw = canonical(wire)
        native = subprocess.run([str(helper)], input=raw, text=True, capture_output=True,
                                check=True, timeout=120)
        assert native.stderr == '', native.stderr
        actual = json.loads(native.stdout)
        assert actual['case_count'] == len(cases)
        for row, observed in zip(cases, actual['results'], strict=True):
            assert row['id'] == observed['id'], name
            assert observed['accepted'] == row['expected_native'], (row['id'], observed)
        result = dict(group=name, language=selected.language, cases=len(cases),
            schema_bytes=len(canonical(schema).encode()),
            schema_sha256=sha256(canonical(schema).encode()).hexdigest(),
            grammar_bytes=actual['grammar_bytes'], native_accepted=actual['accepted_count'],
            parser_accepted=sum(row['expected_parser'] for row in cases),
            parser_only_refusals=[row['id'] for row in cases
                                 if row['expected_native'] and not row['expected_parser']],
            request_sha256=sha256(raw.encode()).hexdigest(),
            native_stdout_sha256=sha256(native.stdout.encode()).hexdigest(), verdict='PASS')
        assert result['native_accepted'] == sum(row['expected_native'] for row in cases)
        results.append(result)
        print(json.dumps(result), flush=True)

    with tempfile.TemporaryDirectory(prefix='res11-wire4-proof-') as temporary:
        app = LibraryApp(Path(temporary) / 'library')
        workspace = app.create_workspace('Synthetic protocol proof')
        topic = app.create_topic(workspace, 'Synthetic selected sources')
        for label in ('alpha', 'beta'):
            original = f'Synthetic {label} source. ' + (label + ' ') * 120 + 'End of synthetic source.'
            app.add_text(workspace, f'Synthetic {label}', original)
            hit, = app.search(workspace, f'Synthetic {label} source.')
            app.save_hit(workspace, topic, hit.ref, hit.revision)
        prepared = module.prepare_research(app, workspace, topic, 'Which synthetic information is recorded?')
        assert len(prepared.sources) == 2
        first_spans = {}
        for span in module.research_spans(prepared):
            first_spans.setdefault(span.source_key, span.key)
        refs = [dict(source_id=source.key, span_ids=[first_spans[source.key]])
                for source in prepared.sources]

        for language in ('en', 'uk'):
            selected = replace(prepared, language=language)
            cases = []
            for count in range(1, module.MAX_CLAIMS + 2):
                for flags in itertools.product((False, True), repeat=count):
                    for status in ('answer', 'abstain'):
                        allowed = count <= module.MAX_CLAIMS and (
                            all(flags) if status == 'answer' else flags[-1] is False)
                        name = f'{status}-{count}-' + ''.join(str(int(flag)) for flag in flags)
                        cases.append(case(name, document(selected, status, flags, refs), allowed))
            for status in ('answer', 'abstain'):
                cases.append(case(status + '-empty-assessment', document(selected, status, [], refs), False))
            evaluate('exhaustive-sufficiency-and-eight-item-bound', selected, cases)

            valid_answer = document(selected, 'answer', [True, True], refs)
            valid_abstain = document(selected, 'abstain', [True, False], refs)
            mutations = []

            def mutate(name, original, edit, expected_native=False, expected_parser=None):
                value = deepcopy(original)
                edit(value)
                mutations.append(case(name, value, expected_native, expected_parser))

            for scalar in (None, 0, 1, 'false', [], {}):
                mutate('missing-sufficient-' + canonical(scalar), valid_abstain,
                       lambda value, scalar=scalar: value['assessment']['missing'].__setitem__('sufficient', scalar))
            mutate('abstain-null-missing', valid_abstain,
                   lambda value: value['assessment'].__setitem__('missing', None))
            mutate('abstain-omitted-missing', valid_abstain,
                   lambda value: value['assessment'].pop('missing'))
            mutate('abstain-object-instead-of-parts', valid_abstain,
                   lambda value: value['assessment'].__setitem__('parts', {}))
            mutate('abstain-empty-missing', valid_abstain,
                   lambda value: value['assessment'].__setitem__('missing', {}))
            mutate('answer-has-missing', valid_answer,
                   lambda value: value['assessment'].__setitem__('missing', item(3, False, refs)))
            mutate('answer-empty-claims', valid_answer, lambda value: value.__setitem__('claims', []))
            mutate('abstain-has-claims', valid_abstain,
                   lambda value: value.__setitem__('claims', valid_answer['claims']))
            mutate('extra-root-field', valid_answer, lambda value: value.__setitem__('extra', 'inert'))
            mutate('extra-assessment-field', valid_answer,
                   lambda value: value['assessment'].__setitem__('extra', 'inert'))
            mutate('extra-evidence-field', valid_answer,
                   lambda value: value['assessment']['parts'][0]['evidence'][0].__setitem__('extra', 'inert'))
            mutate('unknown-wire-version', valid_answer, lambda value: value.__setitem__('schema', 'unrecognized'))
            mutate('nonlocalized-abstention-reason', valid_abstain,
                   lambda value: value.__setitem__('reason', 'unrecognized'))
            mutate('missing-claim-coverage-parser-guard', valid_answer,
                   lambda value: value['claims'][0].__setitem__('covers', [1]), True, False)
            mutate('missing-joint-source-citation-parser-guard', valid_answer,
                   lambda value: value['claims'][0].__setitem__('evidence', [refs[0]['source_id']]), True, False)
            evaluate('malformed-wire-and-retained-parser-guards', selected, mutations)

            # This maximum-source fixture exercises syntax/membership only. It
            # is not reauthenticated, saved, dispatched or used as model QA.
            original = prepared.sources[0]
            raw = 'x' * (module.MAX_SOURCE_BYTES // module.MAX_SOURCES)
            maximal = replace(selected, sources=tuple(replace(original, key=f'E{number}',
                anchor=replace(original.anchor, quote=raw, end=original.anchor.start + len(raw)))
                for number in range(1, module.MAX_SOURCES + 1)))
            request = module.research_request(maximal)
            assert len(request.response_schema.encode()) <= MAX_LOCAL_RESEARCH_SCHEMA
            spans = module.research_spans(maximal)
            assert len(spans) == 64 and len(maximal.sources) == 32
            ownership = {span.key: span.source_key for span in spans}
            source_ids = [source.key for source in maximal.sources]
            candidates = []
            for source in source_ids + ['E0', 'E99', 'unknown']:
                for span in list(ownership) + ['E1.0', 'E1.999', 'unknown', '']:
                    bound = [dict(source_id=source, span_ids=[span])]
                    for status in ('answer', 'abstain'):
                        value = document(maximal, status, [status == 'answer'], bound)
                        candidates.append(case(f'{status}:{source}:{span}', value,
                                               ownership.get(span) == source))
            all_bound = [dict(source_id=source,
                span_ids=[key for key, owner in ownership.items() if owner == source]) for source in source_ids]
            for status in ('answer', 'abstain'):
                candidates.append(case(status + '-all-32-sources-and-64-spans',
                    document(maximal, status, [status == 'answer'], all_bound), True))
            evaluate('maximum-source-span-membership-matrix', maximal, candidates)

    paths = ['common/json-schema-to-grammar.cpp', 'common/common.cpp', 'src/llama-grammar.cpp',
             'src/llama-impl.cpp', 'src/unicode.cpp', 'src/unicode-data.cpp', 'ggml/src/ggml.c']
    assert git('diff', '--name-only', 'HEAD', '--', 'carr-library/src') == ''
    assert sha256((repo / SOURCE).read_bytes()).hexdigest() == SOURCE_SHA256
    assert git('status', '--short', cwd=upstream) == ''
    report = dict(schema='res11-wire4-native-proof/1', created_utc=datetime.now(timezone.utc).isoformat(),
        verdict='PASS', source_freeze=FREEZE, source_sha256=SOURCE_SHA256,
        source_tree=git('rev-parse', FREEZE + ':carr-library/src'),
        wire_schema=module.SCHEMA, upstream_repository='https://github.com/ggml-org/llama.cpp',
        upstream_tag='b6000', upstream_commit=UPSTREAM,
        upstream_sources={path: sha256((upstream / path).read_bytes()).hexdigest() for path in paths},
        upstream_worktree_clean=True, native_executable_sha256=sha256(helper.read_bytes()).hexdigest(),
        native_harness_sha256=sha256(Path(__file__).with_name('native_grammar_probe.cpp').read_bytes()).hexdigest(),
        build_script_sha256=sha256(Path(__file__).with_name('build_native_probe.py').read_bytes()).hexdigest(),
        proof_script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        jsonschema_version=version('jsonschema'), groups=results,
        native_decisions=sum(row['cases'] for row in results),
        parser_decisions=sum(row['cases'] for row in results),
        all_true_abstentions='Rejected for every tested count 1 through 9 and both locales.',
        assessment_bound='All Boolean combinations through 8 items checked; every 9-item combination rejected.',
        source_span_binding='Each of 32 sources crossed with all 64 spans and four invalid span IDs; three invalid source IDs also tested. Both statuses and locales checked.',
        maximum_schema_bytes=max(row['schema_bytes'] for row in results), provider_schema_limit=MAX_LOCAL_RESEARCH_SCHEMA,
        parser_only_guard_cases=sum(len(row['parser_only_refusals']) for row in results),
        campaign_or_source_modified=False, model_calls=0, model_weights_loaded=False,
        fresh_cohort_files_opened=False,
        limitations=['Only structural decoder controls are qualified; no model semantic quality or whole-plan acceptance.',
          'The maximum-source fixture is structural only, not a persisted/authenticated research selection.',
          'Claim coverage and citation-union checks remain parser responsibilities; their grammar-valid refusals are retained explicitly.',
          'Duplicate span-set identity is separately owned in #3748 and is not changed or qualified here.',
          'No vocabulary is loaded; the helper compiles the actual pinned converter/parser/character matcher only.'])
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({key: report[key] for key in ('verdict', 'source_freeze', 'native_decisions',
        'parser_decisions', 'maximum_schema_bytes', 'parser_only_guard_cases', 'model_calls')}, indent=2))


if __name__ == '__main__':
    main()
