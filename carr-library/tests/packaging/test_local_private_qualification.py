"""Offline contracts for the finite local Windows join launcher.

Authored inert recipes exercise orchestration admission. No private code,
credentials, model, Windows result or installed acceptance is fabricated here.
"""
from __future__ import annotations

from contextlib import redirect_stdout, redirect_stderr
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/run_private_installed_qualification.py'
SPEC = importlib.util.spec_from_file_location('local_private_join_under_test', SCRIPT)
subject = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = subject
SPEC.loader.exec_module(subject)


def recipe(*, extra='', changed_directory=False):
    text = 'name: Authored inert contract fixture\non:\n  push:\n    paths:\n      - inert/path\njobs:\n  fixture:\n    steps:\n'
    text += '      - uses: authored/inert-action\n'
    for stage in (*subject.STAGES, subject.CAPTURE):
        text += '      - name: ' + stage.name + '\n'
        directory = 'unreviewed' if changed_directory and stage.key == 'build-core' else stage.directory
        if directory != '.':
            text += '        working-directory: ' + directory + '\n'
        text += '        run: |\n          Write-Output "inert"\n'
    for name in subject.OMITTED:
        text += '      - name: ' + name + '\n        run: |\n          throw "MUST_NOT_RUN"\n'
    return (text + extra).encode()


class RecipeAdmissionTests(unittest.TestCase):
    def admitted(self, raw):
        with patch.object(subject, 'WORKFLOW_SHA256', hashlib.sha256(raw).hexdigest()):
            return subject.extract_recipe(raw)

    def test_exact_finite_recipe_excludes_global_config_remote_storage_and_upload(self):
        scripts = self.admitted(recipe())
        self.assertEqual(set(scripts), {stage.key for stage in (*subject.STAGES, subject.CAPTURE)})
        self.assertEqual(len(scripts), 13)
        self.assertTrue(all('MUST_NOT_RUN' not in script for script in scripts.values()))

    def test_unreviewed_bytes_refuse_before_script_extraction(self):
        with self.assertRaisesRegex(ValueError, 'exact recipe'):
            subject.extract_recipe(recipe())

    def test_even_pinned_fixture_cannot_add_a_new_named_operation(self):
        raw = recipe(extra='      - name: Publish data\n        run: |\n          Write-Output "inert"\n')
        with self.assertRaisesRegex(ValueError, 'step inventory'):
            self.admitted(raw)

    def test_directory_change_and_actions_expression_refuse(self):
        for raw in (recipe(changed_directory=True), recipe().replace(b'Write-Output "inert"', b'${{ secrets.OTHER }}', 1)):
            with self.subTest(raw=hashlib.sha256(raw).hexdigest()):
                with self.assertRaises(ValueError):
                    self.admitted(raw)

    def test_duplicate_step_refuses(self):
        extra = '      - name: ' + subject.STAGES[0].name + '\n        run: |\n          Write-Output "inert"\n'
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            self.admitted(recipe(extra=extra))


class LocalSourceAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='local-join-contract-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.git = Path(shutil.which('git'))

    def repository(self, name, files):
        root = self.root / name
        root.mkdir()
        for name, raw in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        env = subject.git_environment()
        def run(*args):
            return subprocess.run([str(self.git), '-C', str(root), *args], env=env,
                check=True, capture_output=True).stdout.decode().strip()
        run('init', '-q')
        run('add', '.')
        run('-c', 'user.name=Local contract', '-c', 'user.email=contract@example.invalid',
            'commit', '-q', '--no-gpg-sign', '-m', 'Authored inert fixture')
        return root, run('rev-parse', 'HEAD'), run

    def test_real_git_blob_admission_and_assume_unchanged_tamper(self):
        root, commit, run = self.repository('source', {'scope/child.py': b'# inert\n'})
        inventory = subject.admit_checkout(root, self.git, commit, ('scope',))
        self.assertEqual(set(inventory), {'scope/child.py'})
        run('update-index', '--assume-unchanged', 'scope/child.py')
        (root / 'scope/child.py').write_bytes(b'# changed\n')
        with self.assertRaisesRegex(ValueError, 'Source bytes differ'):
            subject.admit_checkout(root, self.git, commit, ('scope',))

    def test_ignored_import_overlay_is_rejected(self):
        root, commit, _ = self.repository('source', {
            'scope/child.py': b'# inert\n', '.gitignore': b'scope/extra.py\n'})
        (root / 'scope/extra.py').write_bytes(b'# extra\n')
        with self.assertRaisesRegex(ValueError, 'extra source files'):
            subject.admit_checkout(root, self.git, commit, ('scope',))

    def test_changed_source_after_plan_refuses(self):
        root, commit, _ = self.repository('source', {'scope/child.py': b'# inert\n'})
        inventory = subject.admit_checkout(root, self.git, commit, ('scope',))
        (root / 'scope/child.py').write_bytes(b'# changed\n')
        with self.assertRaisesRegex(ValueError, 'changed after admission'):
            subject.recheck_sources(self.root, {'source': inventory})

    def test_planning_checks_actual_local_blobs_and_creates_nothing(self):
        workspace = self.root / 'workspace'
        workspace.mkdir()
        raw = recipe()
        # A deliberately small authored repository supplies the same fixed
        # source-admission path as production, without any private payload.
        original_root = self.root
        self.root = workspace
        private, commit, _ = self.repository('private-qualification', {subject.WORKFLOW: raw})
        self.root = original_root
        output = self.root / 'output'
        selection = {'private-qualification': (commit, (subject.WORKFLOW,))}
        before = set(self.root.rglob('*'))
        with patch.object(subject, 'CHECKOUTS', selection), patch.object(subject, 'WORKFLOW_SHA256', hashlib.sha256(raw).hexdigest()):
            result, _, _ = subject.plan(workspace, output, self.git)
        self.assertEqual(result['status'], 'PLANNED_NOT_RUN')
        self.assertEqual(result['actual_installed_join'], 'NOT_RUN')
        self.assertFalse(output.exists())
        self.assertEqual(set(self.root.rglob('*')), before)

    def test_existing_or_nested_output_refuses_before_reading_sources(self):
        workspace = self.root / 'workspace'
        workspace.mkdir()
        for output in (workspace, workspace / 'nested'):
            with self.subTest(output=output), patch.object(subject, 'admit_checkout') as admit:
                with self.assertRaises(ValueError):
                    subject.plan(workspace, output, self.git)
                admit.assert_not_called()

    def test_environment_update_cannot_escape_or_replace_credentials(self):
        output = self.root / 'output'
        target = output / 'temp/owned'
        target.mkdir(parents=True)
        record = self.root / 'environment.txt'
        stage = subject.Stage('fixture', 'fixture', 5, environment=('PRIVATE_JOIN_CORE',))
        record.write_text('PRIVATE_JOIN_CORE=' + str(target) + '\n')
        self.assertEqual(subject.read_stage_environment(record, stage, output), {'PRIVATE_JOIN_CORE': str(target)})
        for line in ('GITHUB_TOKEN=inert', 'PRIVATE_JOIN_CORE=' + str(self.root),
                     'PRIVATE_JOIN_CORE=' + str(target / '..' / '..')):
            record.write_text(line + '\n')
            with self.subTest(line=line), self.assertRaises(ValueError):
                subject.read_stage_environment(record, stage, output)


class ExecutionBoundaryTests(unittest.TestCase):
    def test_actions_pwsh_failure_semantics_wrap_the_unchanged_literal_body(self):
        body = 'nonexistent-fixture-command\nWrite-Output "inert"\n'
        wrapped = subject.actions_powershell_script(body)
        self.assertEqual(wrapped, "$ErrorActionPreference = 'stop'\n" + body
                         + "\nif ((Test-Path -LiteralPath variable:\\LASTEXITCODE)) { exit $LASTEXITCODE }\n")
        self.assertEqual(wrapped.count(body), 1)

    def test_all_ambient_credentials_and_startup_hooks_are_absent_from_child_environment(self):
        with patch.dict(os.environ, {'GITHUB_TOKEN': 'authored-inert-token', 'GH_TOKEN': 'inert-other',
                                    'AWS_SECRET_ACCESS_KEY': 'inert', 'PYTHONPATH': 'foreign',
                                    'PIP_INDEX_URL': 'https://inert.invalid', 'HTTPS_PROXY': 'inert'}, clear=False):
            env = subject.child_environment(Path('/workspace'), Path('/output'),
                Path('/git/git'), Path('/powershell/pwsh'), 'local-' + 'a' * 32)
        for name in ('GITHUB_TOKEN', 'GH_TOKEN', 'AWS_SECRET_ACCESS_KEY', 'PYTHONPATH',
                     'PIP_INDEX_URL', 'HTTPS_PROXY'):
            self.assertNotIn(name, env)
        self.assertEqual(env['GIT_ALLOW_PROTOCOL'], '')
        self.assertEqual(env['GITHUB_SHA'], subject.PRIVATE_COMMIT)

    def test_firewall_recovery_names_only_the_twelve_owned_rules(self):
        run = 'local-' + 'a' * 32
        script = subject.firewall_cleanup_script(run)
        self.assertEqual(script.count("'private-join-"), 12)
        self.assertNotIn('*', script)
        self.assertNotIn('Set-NetFirewallProfile', script)
        self.assertNotIn('SilentlyContinue', script)
        self.assertIn('Get-NetFirewallRule -PolicyStore PersistentStore -ErrorAction Stop', script)
        self.assertIn('Get-NetFirewallRule -PolicyStore ActiveStore -ErrorAction Stop', script)
        with self.assertRaises(ValueError):
            subject.firewall_cleanup_script("local-'; Remove-Item anything")

    def test_non_windows_execution_refuses_before_creating_output(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'new'
            with patch.object(subject.sys, 'platform', 'linux'):
                with self.assertRaisesRegex(ValueError, 'Windows x64'):
                    subject.execute(Path(directory), output, Path('/git'), Path('/pwsh'), {}, {}, {})
            self.assertFalse(output.exists())

    def test_error_reporting_never_echoes_a_supplied_token(self):
        token = 'authored-not-a-real-credential'
        error = io.StringIO()
        with patch.dict(os.environ, {'GITHUB_TOKEN': token}), patch.object(subject, 'ordinary', side_effect=ValueError(token)), redirect_stderr(error), redirect_stdout(io.StringIO()):
            code = subject.main(['--workspace', '.', '--output', 'unused', '--git', '/inert'])
        self.assertEqual(code, 1)
        self.assertNotIn(token, error.getvalue())
        self.assertIn('[REDACTED]', error.getvalue())


if __name__ == '__main__':
    unittest.main()
