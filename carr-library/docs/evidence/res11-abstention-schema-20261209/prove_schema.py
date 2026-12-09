"""Deterministic schema/parser/native-grammar agreement; no model is loaded."""
import argparse
import ast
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

BASE = '0aabd47d669eb08b510648dc3fe7056c9815f007'
UPSTREAM_COMMIT = '4762ad7316dcdec20016ab5985fb46a27902204d'
SOURCE_PATH = 'carr-library/src/carr_library/research/local_answers.py'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository', type=Path, default=Path(__file__).resolve().parents[4])
    parser.add_argument('--upstream', type=Path, required=True)
    parser.add_argument('--native-helper', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    worktree = args.repository.resolve(strict=True)
    upstream = args.upstream.resolve(strict=True)
    native_helper = args.native_helper.resolve(strict=True)
    product = worktree / 'carr-library'
    sys.path[:0] = [str(product / 'src'), str(product)]
    from carr_library.application import LibraryApp
    from carr_library.assistant.models import canonical
    from carr_library.research import local_answers as module
    assert Path(module.__file__).resolve() == (worktree / SOURCE_PATH).resolve()

    def git(*arguments, cwd=worktree):
        return subprocess.check_output(['git', *arguments], cwd=cwd).decode()

    baseline_source = git('show', f'{BASE}:{SOURCE_PATH}')
    current_source = (worktree / SOURCE_PATH).read_text()
    old_defs = {node.name: node for node in ast.parse(baseline_source).body
                if isinstance(node, ast.FunctionDef)}
    new_defs = {node.name: node for node in ast.parse(current_source).body
                if isinstance(node, ast.FunctionDef)}
    protected = ['_parse', '_parse_stored_draft', 'generate_research', 'save_research',
                 'prepare_research', 'research_spans', 'render_research', 'research_request']
    for name in protected:
        assert ast.dump(old_defs[name]) == ast.dump(new_defs[name]), name
    namespace = dict(vars(module))
    exec(compile(ast.Module(body=[old_defs['research_schema']], type_ignores=[]),
                 '<exact baseline research_schema>', 'exec'), namespace)
    baseline_schema = namespace['research_schema']

    results = []
    parser_cases = 0
    with tempfile.TemporaryDirectory(prefix='res11-schema-proof-') as temporary:
        app = LibraryApp(Path(temporary) / 'library')
        workspace = app.create_workspace('Synthetic contract')
        topic = app.create_topic(workspace, 'Synthetic evidence')
        original = 'The synthetic reed observation lasted 37 minutes. No temperature was recorded.'
        app.add_text(workspace, 'Synthetic source', original)
        hit, = app.search(workspace, original)
        app.save_hit(workspace, topic, hit.ref, hit.revision)
        selected = module.prepare_research(app, workspace, topic, 'What information is recorded?')
        for language in ['en', 'uk']:
            localized = replace(selected, language=language)
            reason = module._abstention(language)
            cases = []
            for count in range(1, module.MAX_CLAIMS + 1):
                for flags in itertools.product([False, True], repeat=count):
                    assessment = [dict(requirement=f'Requested component {index + 1}',
                        source_id='E1', span_ids=['E1.1'], sufficient=flag)
                        for index, flag in enumerate(flags)]
                    for status in ['answer', 'abstain']:
                        document = dict(schema=module.SCHEMA, status=status, assessment=assessment,
                            reason='' if status == 'answer' else reason,
                            claims=([dict(text='Synthetic generated prose.', evidence=['E1'],
                                          covers=list(range(1, count + 1)))]
                                    if status == 'answer' else []))
                        text = canonical(document)
                        expected_parser = all(flags) if status == 'answer' else not all(flags)
                        try:
                            module._parse(text, localized)
                            accepted_parser = True
                        except ValueError:
                            accepted_parser = False
                        assert accepted_parser == expected_parser, (flags, status)
                        parser_cases += 1
                        cases.append(dict(
                            id=f'{language}-{count}-{"".join(str(int(f)) for f in flags)}-{status}',
                            text=text, document=document, flags=flags, status=status))
            for name, make_schema in [('baseline', baseline_schema), ('corrected', module.research_schema)]:
                schema = make_schema(localized)
                validator = jsonschema.Draft202012Validator(schema)
                jsonschema.Draft202012Validator.check_schema(schema)
                expected = []
                for row in cases:
                    should_accept = (all(row['flags']) if row['status'] == 'answer' else
                                     (True if name == 'baseline' else not any(row['flags'])))
                    assert validator.is_valid(row['document']) == should_accept, (name, row['id'])
                    expected.append(should_accept)
                wire = dict(schema=schema, cases=[dict(id=row['id'], text=row['text']) for row in cases])
                native = subprocess.run([str(native_helper)], input=canonical(wire),
                    text=True, capture_output=True, check=True, timeout=120)
                observed = json.loads(native.stdout)
                assert native.stderr == '', native.stderr
                assert observed['case_count'] == len(cases)
                for row, actual, expect in zip(cases, observed['results'], expected, strict=True):
                    assert row['id'] == actual['id'] and actual['accepted'] == expect, (name, row['id'], actual)
                results.append(dict(source=name, language=language, cases=len(cases),
                    expected_accepted=sum(expected), actual_accepted=observed['accepted_count'],
                    grammar_bytes=observed['grammar_bytes'],
                    schema_sha256=sha256(canonical(schema).encode()).hexdigest(),
                    native_stdout_sha256=sha256(native.stdout.encode()).hexdigest(), verdict='PASS'))

    llama_paths = ['common/json-schema-to-grammar.cpp', 'common/common.cpp', 'src/llama-grammar.cpp',
                   'src/llama-impl.cpp', 'src/unicode.cpp', 'src/unicode-data.cpp', 'ggml/src/ggml.c']
    assert git('status', '--short', cwd=upstream) == ''
    assert git('rev-parse', 'HEAD', cwd=upstream).strip() == UPSTREAM_COMMIT
    report = dict(schema='res11-abstention-schema-native-proof/1',
        created_utc=datetime.now(timezone.utc).isoformat(), base_sha=BASE,
        changed_source_sha256=sha256(current_source.encode()).hexdigest(),
        baseline_source_sha256=sha256(baseline_source.encode()).hexdigest(),
        protected_functions_ast_equal=protected,
        upstream_repository='https://github.com/ggml-org/llama.cpp', upstream_tag='b6000',
        upstream_commit=UPSTREAM_COMMIT,
        upstream_sources={path: sha256((upstream / path).read_bytes()).hexdigest() for path in llama_paths},
        upstream_worktree_clean=True,
        native_harness_sha256=sha256(Path(__file__).with_name('native_grammar_probe.cpp').read_bytes()).hexdigest(),
        native_executable_sha256=sha256(native_helper.read_bytes()).hexdigest(),
        proof_script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        jsonschema_version=version('jsonschema'), parser_cases=parser_cases,
        schema_and_native_cases=sum(row['cases'] for row in results),
        baseline_all_true_abstentions_reproduced=2 * module.MAX_CLAIMS,
        all_true_abstentions_corrected='All rejected by both JSON Schema and the unchanged pinned native grammar.',
        canonical_abstention='Only missing requested parts are retained. Historical mixed checklists remain parser-valid.',
        results=results, model_calls=0, model_weights_loaded=False,
        limitations=['No semantic quality, Windows NVDA or whole-plan acceptance is implied.',
                     'Native utility compiles the pinned schema converter/parser/matcher only; no application build or install.'])
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({key: report[key] for key in ['base_sha', 'changed_source_sha256',
        'upstream_commit', 'parser_cases', 'schema_and_native_cases', 'model_calls', 'results']}, indent=2))


if __name__ == '__main__':
    main()
