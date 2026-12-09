"""Preserve existing D03 execution; no new application/model invocation."""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path('/workspace/scratch/1bc30265d702')
REPO = ROOT / 'repository'
OUT = ROOT / 'plan6-compat-review/final-common'
TESTED = '96d45c6e75b0c1b06911ab2b99a919b89a757e1d'
TARGET = '20806286ced6fd29c33dee02f41f9e323917f06d'
PREVIOUS = '03de044bc54a322474a51effc408603d089c7d8c'
prior_path = ROOT / 'plan6-compat-review/d03-piper-compatibility.json'
prior = json.loads(prior_path.read_text())


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def ident(path):
    raw = path.read_bytes()
    return dict(path=str(path), bytes=len(raw), sha256=sha(raw))


def git(*args):
    return subprocess.check_output(['git', *args], cwd=REPO)


def blob(commit, path):
    return git('rev-parse', commit + ':' + path).decode().strip()


def nodes(raw):
    output = {}
    def walk(body, prefix=''):
        for node in body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                key = prefix + node.name
                output[key] = ast.dump(node, include_attributes=False)
                walk(node.body, key + '.')
    walk(ast.parse(raw).body)
    return output


module_rows = []
paths = [row['path'] for row in prior['declared_unchanged_core_and_inputs']]
paths.append('carr-library/src/carr_library/native_file_metadata.py')
for path in dict.fromkeys(paths):
    before, after = blob(TESTED, path), blob(TARGET, path)
    assert before == after, path
    module_rows.append(dict(path=path, tested_blob=before, target_blob=after, identical=True))

ast_rows = []
for row in prior['declared_ast_equivalence']:
    path, name = row['path'], row['object']
    a = nodes(git('show', TESTED + ':' + path))[name]
    z = nodes(git('show', TARGET + ':' + path))[name]
    assert a == z, (path, name)
    ast_rows.append(dict(path=path, object=name, ast_sha256=sha(a.encode()), identical=True))

production_path = 'carr-library/src/carr_library/audio/production.py'
old = nodes(git('show', PREVIOUS + ':' + production_path))
new = nodes(git('show', TARGET + ':' + production_path))
changed = [name for name in sorted(set(old) | set(new))
           if old.get(name) != new.get(name) and name not in ('ProductionRunner',)]

log_path = OUT / 'd03-96-full-episode-job-148325250014.log'
raw_log = log_path.read_text()
assert 'ref: ' + TESTED in raw_log and 'EXPECTED_SOURCE: ' + TESTED in raw_log
phases = []
for line in raw_log.splitlines():
    match = re.search(r'([a-z][a-z_]+): PASS (\{.*\})\s*$', line)
    if not match:
        continue
    value = json.loads(match.group(2))
    phases.append(dict(name=match.group(1), result=value))
selected = {row['name']: row['result'] for row in phases}
assert selected['original_and_stress_copy_save_reopen']['lines'] == 48
assert selected['actual_speech_cancel_after_two_chapters']['synthesis_calls'] == 12
assert selected['resume_real_episode']['new_synthesis_calls'] == 36
assert selected['resume_real_episode']['avoided_calls'] == 12
assert selected['one_text_edit']['new_synthesis_calls'] == 1
for name in ['select_and_replace_real_take', 'exact_replay_and_dialogue_excerpt',
             'independent_restore_without_resynthesis']:
    assert selected[name]['new_synthesis_calls'] == 0
assert selected['independent_restore_without_resynthesis']['files'] == 531
assert selected['independent_restore_without_resynthesis']['bytes'] == 973614661
assert len(selected['existing_file_import_handler']['cases']) == 22

source_guards = []
for platform, job in [('windows', 148325252287), ('linux', 148325251468)]:
    path = OUT / f'd03-96-source-{platform}-job-{job}.log'
    text = path.read_text()
    results = []
    for suite, count in [('tests/audio/test_res03_snapshot_content_authority.py', 20),
                         ('tests/audio/test_res03_retained_asset_review.py', 13)]:
        pattern = rf'PASS: {re.escape(suite)}: junit_passed={count}, failed=0, skipped=0, pytest_exit=0'
        assert re.search(pattern, text), (platform, suite)
        results.append(dict(suite=suite, passed=count, failed=0, skipped=0))
    source_guards.append(dict(platform=platform, job_id=job, run_id=48310267492,
                             selected_suites=results, primary=ident(path),
                             overall_run='FAIL_PRESERVED; not promoted to whole-source PASS'))

metadata = json.loads((OUT / 'd03-96-primary-metadata.json').read_text())
job = metadata['jobs']['jobs'][0]
assert job['id'] == 148325250014 and job['conclusion'] == 'success'
artifact = metadata['artifacts']['artifacts'][0]
report = dict(schema='plan6-d03-common-candidate-compatibility/1',
    reviewer='/root/integration_audit', delegated_primary_reader='/root/integration_audit/piper_final_compat',
    recorded_at_utc=datetime.now(timezone.utc).isoformat(),
    decision='SCOPED_D03_FUNCTIONAL_CARRY_SUPPORTED_BY_NEWER_ACTUAL_EPISODE',
    tested_source=TESTED, target_receiver=TARGET, previous_compatible_source=PREVIOUS,
    run_id=48310267248, actual_job_id=148325250014,
    run_url='https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48310267248',
    primary_source_authority='Checkout ref and EXPECTED_SOURCE96d45c6e in the primary execution log. Artifact label fe1bf0 is not the executed source.',
    historical_receipt=ident(prior_path), material_change=dict(
        path=production_path, prior_blob=blob(PREVIOUS, production_path),
        tested_blob=blob(TESTED, production_path), target_blob=blob(TARGET, production_path),
        changed_function_asts=changed,
        assessment='Completed-output/replay/resume/final-publication content snapshots and bounded rehash checks changed after03de. Old unchanged-production receipt alone was insufficient; the newer actual full episode exercises this exact new production blob.'),
    exact_module_identities=module_rows, exact_ast_identities=ast_rows,
    actual_phase_receipts=phases, actual_primary_log=ident(log_path),
    newer_windows_and_linux_content_guards=source_guards,
    original_artifact_metadata=dict(artifact_id=artifact['id'], name=artifact['name'],
        size_in_bytes=artifact['size_in_bytes'], github_digest=artifact['digest'],
        downloaded_here=False, primary_log_and_metadata_preserved=True),
    metadata_file=ident(OUT / 'd03-96-primary-metadata.json'),
    decision_detail='No new Piper synthesis is required for the scoped48-line functional episode. Historical Windows execution remains historical; the newer Linux full episode plus exact core/Piper/inputs and both-OS33content-guard cases cover the material production delta.',
    not_claimed=['A new Windows full-episode execution on208', 'New latency/RSS on208',
                 'Physical keyboard or NVDA from this job', 'Source run48310267492 overallPASS',
                 'Grounded-answer or semantic-admission acceptance', 'WholePlan6DONE'],
    rerun_rule='Only a later material change in this exact production/Piper/cache/input/import/backup closure can invalidate this transfer. Unrelated receiver commits do not trigger inference.',
    new_model_run=False, new_ci=False, git_worktree_mutated=False,
)
path = OUT / 'd03-common-candidate-compatibility.json'
path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
md = OUT / 'd03-common-candidate-compatibility.md'
md.write_text(f'''# D03 compatibility on the common receiver

**Carry the48-line functional Piper episode to `{TARGET}` using the already completed newer execution. No new synthesis is needed.**

The older03de transfer alone was insufficient: `audio/production.py` changed completed-output verification, replay/resume inspection and final publication to bounded content rehash checks. A newer actual full episode already executes the new production blob.

- Primary run: [48310267248](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48310267248), job148325250014, SUCCESS.
- Executed source: `{TESTED}`, established by checkout ref and EXPECTED_SOURCE in the primary log. Artifact name fe1bf0 is not the executed identity.
- Production blob: `{blob(TARGET, production_path)}`, byte-identical between the tested source and208.
- Native metadata helper: `{blob(TARGET, 'carr-library/src/carr_library/native_file_metadata.py')}`, also byte-identical.
- All23 previously declared core/input objects, plus native metadata, match the newer tested source. All seven declared class/function ASTs match, including StudioController, typed import, Piper profile registration and playback workspace.

## Existing actual behavior

The primary log records48lines,22 existing file-import cases, cancellation after12 synthesized lines, resume with36 new calls and12 reused lines, a single text edit with1 new call, and take selection/replacement, exact replay and independent restore with0 new calls. The restored project has531files and973614661bytes. These are measurements of the existing source96 job, not a new receiver execution.

Windows and Linux source jobs in run48310267492 each pass the exact new content-authority20cases and retained-asset13cases, with zero failures/skips in those suites. The overall source workflow remains FAIL because other required suites lacked the FFmpeg fixture; that failure is preserved and is not relabeled as a whole-source PASS. The actual full-episode job separately uses real speech/media execution successfully.

The historical Windows full episode, newer Linux actual production route and both-OS changed-guard evidence support this bounded functional transfer. They do not establish new Windows timing, physical keyboard/NVDA, D12-B, grounded answers, or whole Plan6 completion.

Primary logs and their hashes, exact function/module identities and all phase receipts are retained in the companion JSON under `{OUT}`. Only a later change in the reached production/Piper/cache/input/import/backup closure requires another decision; unrelated receiver commits do not trigger synthesis.
''', encoding='utf-8')
print(json.dumps(dict(decision=report['decision'], target=TARGET,
                     unchanged_module_objects=len(module_rows), unchanged_asts=len(ast_rows),
                     files=[ident(path), ident(md)]), indent=2))
