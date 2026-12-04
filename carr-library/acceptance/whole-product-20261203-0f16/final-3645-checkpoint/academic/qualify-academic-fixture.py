"""Compare only the real academic SQLite fixture on one Windows runner."""
from __future__ import annotations

import ast
from contextlib import closing, contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
import types
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = 'Oleksii-debug/AudioTacticalFPS'
BRANCH = 'diagnostics/res02-academic-fixture-20261204-0f16'
BASE_SOURCE = 'f13128e8754a9cb1a1c73b7713a7eaa6c8cc8b95'
BASE_TEST = '0273c8a1f4ec9fe3b37bc32e27f5f952b4a49b9f'
FIXED_TEST = 'c30d5439d5b13ba9cb69bea4c4d8facedc7750dc'
SUITE = 'tests/research/test_academic_library.py'
HELPER = 'scripts/qualify_academic_fixture.py'
WORKFLOW = '.github/workflows/res02-academic-fixture.yml'
EXPECTED_NODE_IDS = [
    "tests/research/test_academic_library.py::test_reference_only_persists_without_inventing_a_source",
    "tests/research/test_academic_library.py::test_scoped_identity_and_real_document_link",
    "tests/research/test_academic_library.py::test_optimistic_edit_and_archive_preserve_concurrent_notes",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change0]",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change1]",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change2]",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change3]",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change4]",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change5]",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change6]",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change7]",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change8]",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change9]",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change10]",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change11]",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change12]",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change13]",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change14]",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change15]",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change16]",
    "tests/research/test_academic_library.py::test_invalid_values_never_publish_partial_reference[change17]",
    "tests/research/test_academic_library.py::test_normalized_identifiers_are_valid_and_do_not_guess",
    "tests/research/test_academic_library.py::test_search_tags_pagination_and_reading_sort_are_scoped",
    "tests/research/test_academic_library.py::test_year_sort_puts_known_numeric_years_before_unknown_dates",
    "tests/research/test_academic_library.py::test_duplicate_suggestions_are_explained_and_never_merge",
    "tests/research/test_academic_library.py::test_sparse_metadata_never_creates_title_only_duplicate_groups",
    "tests/research/test_academic_library.py::test_reference_payload_limit_precedes_materialization[preview]",
    "tests/research/test_academic_library.py::test_reference_payload_limit_precedes_materialization[duplicates]",
    "tests/research/test_academic_library.py::test_reference_payload_limit_precedes_materialization[export]",
    "tests/research/test_academic_library.py::test_reference_count_limit_precedes_materialization",
    "tests/research/test_academic_library.py::test_reference_payload_preflight_is_scoped_and_accepts_exact_boundary",
    "tests/research/test_academic_library.py::test_duplicate_preview_budget_rejects_before_suggestion_allocation",
    "tests/research/test_academic_library.py::test_duplicate_preview_budget_preserves_overlapping_identifier_matches",
    "tests/research/test_academic_library.py::test_archived_workspace_checks_keep_references_but_deny_access",
    "tests/research/test_academic_library.py::test_full_validation_rejects_corrupted_metadata_and_search_cache[authors-{}]",
    "tests/research/test_academic_library.py::test_full_validation_rejects_corrupted_metadata_and_search_cache[tags-[\"a\", \"a\"]]",
    "tests/research/test_academic_library.py::test_full_validation_rejects_corrupted_metadata_and_search_cache[search_text-forged search]",
    "tests/research/test_academic_library.py::test_full_validation_rejects_corrupted_metadata_and_search_cache[doi-10.1234/UPPER]",
    "tests/research/test_academic_library.py::test_identity_and_delete_guards_keep_archival_history",
    "tests/research/test_academic_library.py::test_csl_preview_is_read_only_shows_unsupported_and_batch_duplicates",
    "tests/research/test_academic_library.py::test_csl_selected_import_is_explicit_and_rechecks_duplicates",
    "tests/research/test_academic_library.py::test_import_selection_is_not_implicitly_authorized_for_another_library",
    "tests/research/test_academic_library.py::test_failed_later_insert_rolls_back_whole_selected_batch",
    "tests/research/test_academic_library.py::test_invalid_import_never_returns_a_partial_batch[ris-TY  - BOOK\\nTI  - Incomplete\\n]",
    "tests/research/test_academic_library.py::test_invalid_import_never_returns_a_partial_batch[ris-TY  - BOOK\\nTI  - One\\nER  -\\nTY  - BOOK\\nTI  - Incomplete]",
    "tests/research/test_academic_library.py::test_invalid_import_never_returns_a_partial_batch[ris-TY  - BOOK\\nTI  - One\\nTI  - Conflicting\\nER  -\\n]",
    "tests/research/test_academic_library.py::test_invalid_import_never_returns_a_partial_batch[csl-json-[{\"title\":\"A\",\"title\":\"B\"}]]",
    "tests/research/test_academic_library.py::test_invalid_import_never_returns_a_partial_batch[csl-json-[{\"title\":\"A\"},{\"title\":false}]]",
    "tests/research/test_academic_library.py::test_invalid_import_never_returns_a_partial_batch[csl-json-[{\"title\":\"A\",\"issued\":{\"date-parts\":[[true]]}}]]",
    "tests/research/test_academic_library.py::test_invalid_import_never_returns_a_partial_batch[csl-json-[{\"title\":\"A\",\"volume\":NaN}]]",
    "tests/research/test_academic_library.py::test_invalid_import_never_returns_a_partial_batch[csl-json-[{\"title\":\"A\",\"URL\":\"file:///private\"}]]",
    "tests/research/test_academic_library.py::test_invalid_import_never_returns_a_partial_batch[csl-json-[{\"title\":\"A\",\"type\":\"\\u202eunsafe\"}]]",
    "tests/research/test_academic_library.py::test_invalid_import_never_returns_a_partial_batch[csl-json-[{\"title\":\"A\",\"bad\\nfield\":\"ignored\"}]]",
    "tests/research/test_academic_library.py::test_invalid_import_never_returns_a_partial_batch[csl-json-\\xff]",
    "tests/research/test_academic_library.py::test_import_count_and_byte_limits_are_explicit",
    "tests/research/test_academic_library.py::test_ris_retains_ordered_names_metadata_multiline_and_explicit_ignored_fields",
    "tests/research/test_academic_library.py::test_export_omits_personal_notes_unless_explicitly_selected[ris]",
    "tests/research/test_academic_library.py::test_export_omits_personal_notes_unless_explicitly_selected[bibtex]",
    "tests/research/test_academic_library.py::test_export_omits_personal_notes_unless_explicitly_selected[csl-json]",
    "tests/research/test_academic_library.py::test_export_omits_personal_notes_unless_explicitly_selected[csv]",
    "tests/research/test_academic_library.py::test_export_omits_personal_notes_unless_explicitly_selected[text]",
    "tests/research/test_academic_library.py::test_exports_use_selected_scope_and_do_not_silently_export_only_first_page",
    "tests/research/test_academic_library.py::test_csv_untrusted_text_is_formula_safe_and_reversible",
    "tests/research/test_academic_library.py::test_ris_tag_injection_remains_inside_the_abstract_and_notes",
    "tests/research/test_academic_library.py::test_bibtex_escapes_syntax_and_does_not_invent_doctoral_degree",
    "tests/research/test_academic_library.py::test_csl_literal_author_and_identifier_roundtrip",
    "tests/research/test_academic_library.py::test_statistics_separate_archived_records_from_active_reading_work",
    "tests/research/test_academic_library.py::test_doi_proxy_percent_decoding_is_once_and_bare_percent_is_literal",
    "tests/research/test_academic_library.py::test_doi_resolver_urls_reject_ambiguous_or_malformed_input[https://doi.org.evil.example/10.1000/test]",
    "tests/research/test_academic_library.py::test_doi_resolver_urls_reject_ambiguous_or_malformed_input[https://user@doi.org/10.1000/test]",
    "tests/research/test_academic_library.py::test_doi_resolver_urls_reject_ambiguous_or_malformed_input[https://doi.org:443/10.1000/test]",
    "tests/research/test_academic_library.py::test_doi_resolver_urls_reject_ambiguous_or_malformed_input[https://doi.org/10.1000/test?tracking=1]",
    "tests/research/test_academic_library.py::test_doi_resolver_urls_reject_ambiguous_or_malformed_input[https://doi.org/10.1000/test#fragment]",
    "tests/research/test_academic_library.py::test_doi_resolver_urls_reject_ambiguous_or_malformed_input[https://doi.org/10.1000/a%2G]",
    "tests/research/test_academic_library.py::test_doi_resolver_urls_reject_ambiguous_or_malformed_input[https://doi.org/10.1000/a%FF]",
    "tests/research/test_academic_library.py::test_doi_resolver_urls_reject_ambiguous_or_malformed_input[https://doi.org/10.1000/a%00]",
    "tests/research/test_academic_library.py::test_non_ascii_doi_case_never_causes_wrong_duplicate_skip",
    "tests/research/test_academic_library.py::test_ris_full_publication_title_precedes_journal_abbreviation_with_warning",
    "tests/research/test_academic_library.py::test_reference_scan_byte_budget_rejects_before_decoding[preview]",
    "tests/research/test_academic_library.py::test_reference_scan_byte_budget_rejects_before_decoding[duplicates]",
    "tests/research/test_academic_library.py::test_reference_scan_byte_budget_rejects_before_decoding[export]",
    "tests/research/test_academic_library.py::test_reference_scan_byte_budget_rejects_before_decoding[selected_import]",
    "tests/research/test_academic_library.py::test_reference_scan_count_budget_rejects_before_decoding",
    "tests/research/test_academic_library.py::test_reference_scan_budget_excludes_foreign_and_archived_data",
    "tests/research/test_academic_library.py::test_reference_scan_counts_stored_utf8_bytes_with_an_inclusive_boundary",
    "tests/research/test_academic_library.py::test_reference_scan_count_boundary_and_empty_library",
    "tests/research/test_academic_library.py::test_reference_scan_keeps_full_stored_metadata_validation",
    "tests/research/test_academic_library.py::test_duplicate_preview_budget_rejects_fanout_without_mutating_references",
    "tests/research/test_academic_library.py::test_duplicate_preview_budget_preserves_sorted_deduplicated_matches",
    "tests/research/test_academic_library.py::test_duplicate_preview_budget_rejects_before_constructing_the_first_entry[4-ris]",
    "tests/research/test_academic_library.py::test_duplicate_preview_budget_rejects_before_constructing_the_first_entry[4-csl-json]",
    "tests/research/test_academic_library.py::test_duplicate_preview_budget_rejects_before_constructing_the_first_entry[4-bibtex]",
    "tests/research/test_academic_library.py::test_duplicate_preview_budget_rejects_before_constructing_the_first_entry[5-ris]",
    "tests/research/test_academic_library.py::test_duplicate_preview_budget_rejects_before_constructing_the_first_entry[5-csl-json]",
    "tests/research/test_academic_library.py::test_duplicate_preview_budget_rejects_before_constructing_the_first_entry[5-bibtex]",
    "tests/research/test_academic_library.py::test_duplicate_preview_accepts_maximum_nonduplicate_batch",
    "tests/research/test_academic_library.py::test_duplicate_preview_default_budget_handles_many_matching_references",
    "tests/research/test_academic_library.py::test_duplicate_preview_budget_rejects_fanout_without_writes[ris]",
    "tests/research/test_academic_library.py::test_duplicate_preview_budget_rejects_fanout_without_writes[csl-json]",
    "tests/research/test_academic_library.py::test_duplicate_preview_preserves_complete_deduplicated_matches",
    "tests/research/test_academic_library.py::test_maximum_nonduplicate_preview_is_not_truncated",
    "tests/research/test_academic_library.py::test_duplicate_metadata_preflight_counts_utf8_before_decoding",
    "tests/research/test_academic_library.py::test_duplicate_metadata_budget_excludes_other_libraries_and_archived_rows",
    "tests/research/test_academic_library.py::test_duplicate_lookup_keeps_complete_stored_metadata_validation[notes-Changed without search index]",
    "tests/research/test_academic_library.py::test_duplicate_lookup_keeps_complete_stored_metadata_validation[authors-[\"Author\", \"Other\"]]",
    "tests/research/test_academic_library.py::test_duplicate_lookup_keeps_complete_stored_metadata_validation[search_text-forged]",
    "tests/research/test_academic_library.py::test_duplicate_lookup_keeps_complete_stored_metadata_validation[doi-10.1234/UPPER]"
]
PINS = {
    'scripts/ci_check.py': 'c97435cdd5f2bd61cc8426016a8323c4efc69a89',
    'src/carr_library/research/academic_library.py': 'f4420ac94bc1978537c87fa05d13d56886d15580',
    'src/carr_library/storage/revisions.py': '768a3213baa01428a02e9b83929c8b7917fe6464',
    'src/carr_library/storage/research_schema.py': '52d77986d00c81c498c9a86b4d01173fa34ae08b',
    'src/carr_library/storage/academic_schema.py': '7332699fcb62950463fcb29e5112d2afa4a238c3',
    'src/carr_library/audio/capture_process.py': 'f55ee680c0d1e0924f030c60e1532dcd14670da6',
    'src/carr_library/audio/windows_job.py': '64953a31f6949c9f85ff5a2c6426f6126715e473',
    'tests/conftest.py': '2251b28b216497cf8a4b31a0bbef50d3c09ae58e',
    'pyproject.toml': 'af9a5c2571cb9577740fdaacc2d67e560893ecf0',
    'packaging/windows-semantic-cp311.lock': '1179b719c5e61dd8098ffe353d3160ddc5599b8e',
}
OLD_SCHEMA = b"    connection.executescript(SCHEMAS[CURRENT_SCHEMA_VERSION])\n"
NEW_SCHEMA = b"    connection.executescript('BEGIN;\\n' + SCHEMAS[CURRENT_SCHEMA_VERSION])\n"
OLD_BEGIN = b"    connection.execute('BEGIN')\n    yield connection\n"
NEW_BEGIN = b"    connection.commit()\n    connection.execute('BEGIN')\n    yield connection\n"


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def identity(data):
    return {
        'bytes': len(data),
        'sha256': hashlib.sha256(data).hexdigest(),
        'git_blob': hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest(),
    }


def git(*arguments):
    result = subprocess.run(['git', *arguments], cwd=ROOT.parent, check=True,
                            capture_output=True, timeout=20)
    require(len(result.stdout) <= 2 * 1024 * 1024, 'Git metadata exceeds its bound.')
    return result.stdout.decode('utf-8').strip()


def source_snapshot(expected_test):
    result = {}
    for name, expected in {**PINS, SUITE: expected_test}.items():
        path = ROOT / name
        require(path.is_file() and not path.is_symlink(), 'Missing or linked source: ' + name)
        item = identity(path.read_bytes())
        require(item['git_blob'] == expected, 'Source identity mismatch: ' + name)
        result[name] = item
    for line in git('ls-tree', '-r', BASE_SOURCE, '--',
                    'carr-library/src', 'carr-library/bootstrap').splitlines():
        metadata, name = line.split('\t', 1)
        mode, kind, expected = metadata.split()
        if kind != 'blob' or not name.endswith('.py'):
            continue
        require(mode == '100644', 'Unexpected production Python mode.')
        path = ROOT.parent / name
        require(path.is_file() and not path.is_symlink(), 'Missing production Python file.')
        item = identity(path.read_bytes())
        require(item['git_blob'] == expected, 'Production Python changed: ' + name)
        result[name] = item
    return result


def inverse_fixed(data):
    require(data.count(NEW_SCHEMA) == data.count(NEW_BEGIN) == 1, 'Fixture delta not unique.')
    original = data.replace(NEW_SCHEMA, OLD_SCHEMA).replace(NEW_BEGIN, OLD_BEGIN)
    require(identity(original)['git_blob'] == BASE_TEST, 'Fixture inverse is not the original.')
    old_tree, new_tree = ast.parse(original), ast.parse(data)
    old_tests = [ast.dump(n, include_attributes=False) for n in old_tree.body
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith('test_')]
    new_tests = [ast.dump(n, include_attributes=False) for n in new_tree.body
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith('test_')]
    require(len(old_tests) == 52 and old_tests == new_tests, 'Original test bodies or decorators changed.')
    return original


def database_state(db):
    return {
        'schema': list(db.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')),
        'user_version': db.execute('PRAGMA user_version').fetchone()[0],
        'foreign_keys': db.execute('PRAGMA foreign_keys').fetchone()[0],
        'recursive_triggers': db.execute('PRAGMA recursive_triggers').fetchone()[0],
        'journal_mode': db.execute('PRAGMA journal_mode').fetchone()[0],
        'synchronous': db.execute('PRAGMA synchronous').fetchone()[0],
        'workspace': list(db.execute('SELECT * FROM workspace ORDER BY id')),
        'workspace_meta': list(db.execute('SELECT * FROM workspace_meta ORDER BY workspace')),
        'reference_count': db.execute('SELECT COUNT(*) FROM academic_reference').fetchone()[0],
    }


def inspect_fixture(label, data, work):
    module = types.ModuleType('_academic_fixture_' + label)
    module.__file__ = str(ROOT / SUITE)
    exec(compile(data, module.__file__, 'exec'), module.__dict__)
    directory = work / (label + '-fixture')
    directory.mkdir()
    started = time.monotonic()
    generator = module.db.__wrapped__(directory)
    db = next(generator)
    setup_seconds = time.monotonic() - started
    try:
        require(db.isolation_level is None and db.in_transaction, 'Yielded transaction differs.')
        state = database_state(db)
        require(state['user_version'] == 6 and state['foreign_keys'] == 1
                and state['recursive_triggers'] == 1, 'Fixture integrity pragmas differ.')
        require(len(state['workspace']) == len(state['workspace_meta']) == 2
                and state['reference_count'] == 0, 'Fixture seed inventory differs.')
        with closing(sqlite3.connect(directory / 'academic.sqlite', isolation_level=None)) as other:
            durable = database_state(other)
        # Per-connection safety PRAGMAs are not persisted in the database.
        persisted = ('schema', 'user_version', 'workspace', 'workspace_meta', 'reference_count')
        require(all(state[k] == durable[k] for k in persisted),
                'The second connection cannot see committed schema and seeds.')
        db.rollback()
        require(not db.in_transaction, 'Rollback did not finish the empty test transaction.')
        after_rollback = database_state(db)
        require(after_rollback == state, 'Rollback removed or changed durable fixture state.')
        return {'status': 'PASS', 'setup_seconds': round(setup_seconds, 6),
                'state': state, 'isolation_level': None, 'yielded_in_transaction': True,
                'second_connection_committed_seed': True, 'rollback_retains_seed': True}
    finally:
        try:
            next(generator)
        except StopIteration:
            pass
        else:
            raise AssertionError('Fixture did not close after its single yield.')


@contextmanager
def retained_descriptors(stdout_path, stderr_path):
    sys.stdout.flush()
    sys.stderr.flush()
    saved_out, saved_err = os.dup(1), os.dup(2)
    try:
        with stdout_path.open('xb') as output, stderr_path.open('xb') as errors:
            os.dup2(output.fileno(), 1)
            os.dup2(errors.fileno(), 2)
            try:
                yield
            finally:
                sys.stdout.flush()
                sys.stderr.flush()
                os.dup2(saved_out, 1)
                os.dup2(saved_err, 2)
    finally:
        os.close(saved_out)
        os.close(saved_err)


def run_suite(ci, label, results, work):
    phase = results / label
    phase.mkdir()
    report = phase / 'junit.xml'
    output, errors = phase / 'stdout.log', phase / 'stderr.log'
    env = dict(os.environ)
    for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH', 'CARR_CI_ALLOW_LOOPBACK'):
        env.pop(key, None)
    env['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
    env['PYTHONPATH'] = os.pathsep.join((str(ROOT / 'src'), str(ROOT)))
    env.update(ORT_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_TELEMETRY='1',
               HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')
    command = [
        sys.executable, '-c', 'REQUIRE_ALL_COLLECTED = True\n' + ci.PYTEST_CHILD,
        'offline', 'source', str(ROOT), '-o', 'addopts=',
        '-o', 'tmp_path_retention_policy=failed', '-o', 'xfail_strict=true',
        '-o', 'faulthandler_timeout=0', '-vv', '--durations=5', '--junitxml', str(report),
        '--basetemp', str(work / (label + '-pytest')), '--', str(ROOT / SUITE),
    ]
    record = {'label': label, 'status': 'FAIL', 'timeout_seconds': 600,
              'source_test_blob': identity((ROOT / SUITE).read_bytes())['git_blob']}
    started = time.monotonic()
    try:
        with retained_descriptors(output, errors):
            record['pytest_exit'] = ci._run_test_process(command, env=env, timeout=600)
    except Exception as exc:
        record['exception_type'] = type(exc).__name__
        record['exception'] = str(exc)[:32000]
    record['elapsed_seconds'] = round(time.monotonic() - started, 6)
    for name, path in (('stdout', output), ('stderr', errors)):
        require(path.stat().st_size <= ci.PROCESS_LOG_LIMIT_BYTES, 'Original log exceeds ci_check cap.')
        raw = path.read_bytes()
        record[name] = {'path': str(path.relative_to(ROOT)), **identity(raw)}
        print('ACADEMIC_' + label.upper() + '_' + name.upper() + '_BEGIN', flush=True)
        sys.stdout.buffer.write(raw)
        sys.stdout.buffer.flush()
        print('\nACADEMIC_' + label.upper() + '_' + name.upper() + '_END', flush=True)
    stdout = output.read_text(encoding='utf-8')
    printed = re.findall(r'^(tests/research/test_academic_library\.py::.+?)\s+PASSED(?:\s+\[\s*\d+%\])?\s*$',
                         stdout, re.MULTILINE)
    record['printed_passed_nodes'] = printed
    record['junit_present'] = report.is_file()
    if report.is_file():
        raw = report.read_bytes()
        record['junit'] = {'path': str(report.relative_to(ROOT)), **identity(raw)}
        try:
            cases = list(ET.fromstring(raw).iter('testcase'))
            names = [SUITE + '::' + c.attrib['name'] for c in cases]
            failed = sum(any(c.find(tag) is not None for tag in ('failure', 'error')) for c in cases)
            skipped = sum(c.find('skipped') is not None for c in cases)
            record.update(collected=len(cases), failed=failed, skipped=skipped,
                          unique_nodes=len(set(names)), junit_nodes=names)
            complete = (len(cases) == len(set(names)) == 107 and not failed and not skipped
                        and set(names) == set(EXPECTED_NODE_IDS)
                        and len(printed) == len(set(printed)) == 107
                        and set(printed) == set(EXPECTED_NODE_IDS))
            if record.get('pytest_exit') == 0 and complete and 'exception_type' not in record:
                record['status'] = 'PASS'
        except (ET.ParseError, KeyError) as exc:
            record['junit_error'] = type(exc).__name__ + ': ' + str(exc)
    (phase / 'outcome.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n',
                                      encoding='utf-8')
    print(json.dumps({'phase': label, 'status': record['status'],
                      'elapsed_seconds': record['elapsed_seconds'],
                      'collected': record.get('collected'),
                      'printed_passed': len(printed)}, ensure_ascii=False), flush=True)
    return record


def main():
    require(sys.platform == 'win32' and sys.version_info[:2] == (3, 11), 'Windows CPython 3.11 required.')
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY, 'Wrong repository.')
    require(os.environ.get('GITHUB_REF') == 'refs/heads/' + BRANCH, 'Wrong diagnostic branch.')
    head = git('rev-parse', 'HEAD')
    require(head == os.environ.get('GITHUB_SHA'), 'Event checkout differs.')
    require(git('rev-parse', 'HEAD^') == BASE_SOURCE, 'Diagnostic parent must be exact F131.')
    allowed = {'carr-library/' + SUITE, 'carr-library/' + HELPER, WORKFLOW}
    require(set(git('diff', '--name-only', BASE_SOURCE, head).splitlines()) == allowed,
            'Diagnostic commit changed unexpected source paths.')
    results = ROOT / 'academic-fixture-results'
    results.mkdir()
    work = Path(os.environ['RUNNER_TEMP']) / ('academic-fixture-' + head[:12])
    work.mkdir()
    before = source_snapshot(FIXED_TEST)
    fixed = (ROOT / SUITE).read_bytes()
    baseline = inverse_fixed(fixed)
    sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
    import importlib.metadata
    pins = dict(re.findall(r'^([A-Za-z0-9_.-]+)==([^\s]+)',
                          (ROOT / 'packaging/windows-semantic-cp311.lock').read_text(), re.MULTILINE))
    require(len(pins) == 55 and all(importlib.metadata.version(n) == version
                                   for n, version in pins.items()), 'Full runtime lock differs.')
    require(importlib.metadata.version('pytest') == '9.0.2'
            and importlib.metadata.version('reportlab') == '4.4.9', 'Test dependencies differ.')
    spec = importlib.util.spec_from_file_location('_academic_ci_check', ROOT / 'scripts/ci_check.py')
    ci = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ci)
    require(ci.ROOT == ROOT and ci.SUITE_TIMEOUT_SECONDS == 600, 'ci_check source contract differs.')
    report = {
        'schema': 'resonance-academic-fixture-comparison/1', 'status': 'FAIL',
        'source_commit': BASE_SOURCE, 'diagnostic_commit': head,
        'baseline_test_blob': BASE_TEST, 'fixed_test_blob': FIXED_TEST,
        'original_test_functions_preserved': 52, 'required_unique_cases_per_module': 107,
        'original_timeout_cause': 'UNDETERMINED', 'full_product_qualification': 'NOT_RUN',
        'source_before': before, 'runtime_pins': pins,
        'python': sys.version, 'sqlite': sqlite3.sqlite_version,
    }
    try:
        baseline_fixture = inspect_fixture('baseline', baseline, work)
        fixed_fixture = inspect_fixture('candidate', fixed, work)
        require(baseline_fixture['state'] == fixed_fixture['state'], 'Fixture logical state differs.')
        report['fixture_equivalence'] = {'status': 'PASS', 'baseline': baseline_fixture,
                                        'candidate': fixed_fixture}
        (ROOT / SUITE).write_bytes(baseline)
        source_snapshot(BASE_TEST)
        report['baseline'] = run_suite(ci, 'baseline', results, work)
        source_snapshot(BASE_TEST)
        (ROOT / SUITE).write_bytes(fixed)
        source_snapshot(FIXED_TEST)
        report['candidate'] = run_suite(ci, 'candidate', results, work)
        require(report['candidate']['status'] == 'PASS', 'Corrected whole module did not pass all 107 cases.')
        report['status'] = 'PASS'
    except Exception as exc:
        report['failure'] = type(exc).__name__ + ': ' + str(exc)
    finally:
        try:
            path = ROOT / SUITE
            require(path.is_file() and not path.is_symlink(), 'Cannot restore replaced test path.')
            path.write_bytes(fixed)
            after = source_snapshot(FIXED_TEST)
            require(after == before, 'Source changed during comparative qualification.')
            report['source_after'] = after
            report['candidate_test_restored'] = True
        except Exception as exc:
            report['status'] = 'FAIL'
            report['restoration_failure'] = type(exc).__name__ + ': ' + str(exc)
        report['baseline_failure_reclassified'] = False
        (results / 'qualification.json').write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print('ACADEMIC_FIXTURE_QUALIFICATION ' + json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
