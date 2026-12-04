"""Prevent same-repository RES-15 PRs from silently skipping both source jobs.

This tests the checkout's workflow text, not the live Actions scheduler.
"""
from pathlib import Path
import re

import pytest

WORKFLOW = (Path(__file__).resolve().parents[3] /
            '.github/workflows/res15-integrated-source.yml')
PREFIXES = (
    'resonance/res15-pr-',
    'resonance/res15-qualification-',
    'resonance/res03-stem-label-authority-',
)
REPO_GUARD = (
    "github.event_name != 'pull_request' || "
    "(github.event.pull_request.head.repo.full_name == github.repository && ("
)


@pytest.mark.parametrize('job', ['windows-source', 'linux-retention'])
def test_exact_source_pr_admission(job):
    source = WORKFLOW.read_text(encoding='utf-8')
    match = re.search(r'^  ' + re.escape(job) + r':\n    if: (.+)$',
                      source, flags=re.MULTILINE)
    assert match is not None, job
    required = REPO_GUARD + ' || '.join(
        "startsWith(github.head_ref, '" + prefix + "')" for prefix in PREFIXES
    ) + '))'
    assert match.group(1).strip() == required
    section = source.split('  ' + job + ':\n', 1)[1]
    section = re.split(r'(?m)^  [\w-]+:\s*$', section, maxsplit=1)[0]
    assert "ref: ${{ github.event.pull_request.head.sha || github.sha }}" in section


def test_qualification_branch_has_both_event_routes():
    source = WORKFLOW.read_text(encoding='utf-8')
    triggers = source.split('\npermissions:', 1)[0]
    assert "      - 'resonance/res15-qualification-*'" in triggers
    assert re.search(r'(?m)^  pull_request:\n    branches:\n'
                     r'      - resonance/cloud-handoff\n    paths:\n'
                     r"      - '\.github/workflows/res15-integrated-source\.yml'$",
                     triggers)


def test_admission_regression_is_selected_on_both_platforms():
    source = WORKFLOW.read_text(encoding='utf-8')
    selector = 'tests/packaging/test_res15_workflow_admission.py'
    commands = [line for line in source.splitlines()
                if selector in line and 'python -B scripts/' in line]
    assert len(commands) == 2
    assert sum('Tee-Object' in line for line in commands) == 1
    assert sum('| tee ' in line for line in commands) == 1


# Current merged-lane regressions must remain in both exact-source jobs.
PORTABLE_CURRENT = (
    'tests/reader/test_utterance_boundaries.py',
    'tests/test_res07_numeric_admission.py',
    'tests/search/test_res11_exact_edition_holdout.py',
    'tests/extract/test_ocr_page_coverage.py',
)
TLS_CURRENT = 'tests/security/test_update_https.py'


@pytest.mark.parametrize('job', ['windows-source', 'linux-retention'])
def test_current_cross_module_selection_and_loopback_scope(job):
    source = WORKFLOW.read_text(encoding='utf-8')
    section = source.split('  ' + job + ':\n', 1)[1]
    section = re.split(r'(?m)^  [\w-]+:\s*$', section, maxsplit=1)[0]
    commands = [line.split() for line in section.splitlines()
                if 'python -B scripts/ci_check.py ' in line]
    for selector in (*PORTABLE_CURRENT, TLS_CURRENT):
        selected = [cmd for cmd in commands if selector in cmd]
        assert len(selected) == 1, selector
        command, = selected
        assert command.count(selector) == 1
        assert ('--allow-loopback' in command) == (selector == TLS_CURRENT)
        if selector == TLS_CURRENT:
            assert [arg for arg in command if arg.startswith('tests/')] == [selector]


# The Windows handoff uses the already pinned FFmpeg; the POSIX retention
# job has no corresponding pinned binary setup. No loopback allowance needed.
TRUST_CURRENT = 'tests/security/test_trust_file_boundaries.py'
PROFILE_CURRENT = 'tests/assistant/test_res06_registered_profile_handoff.py'


@pytest.mark.parametrize('job', ['windows-source', 'linux-retention'])
def test_current_trust_and_profile_selection(job):
    source = WORKFLOW.read_text(encoding='utf-8')
    section = source.split('  ' + job + ':\n', 1)[1]
    section = re.split(r'(?m)^  [\w-]+:\s*$', section, maxsplit=1)[0]
    commands = [line.split() for line in section.splitlines()
                if 'python -B scripts/ci_check.py ' in line]
    for selector, expected in ((TRUST_CURRENT, 1),
                               (PROFILE_CURRENT, int(job == 'windows-source'))):
        selected = [cmd for cmd in commands if selector in cmd]
        assert len(selected) == expected, selector
        for command in selected:
            assert command.count(selector) == 1
            assert '--allow-loopback' not in command


# Protect current integrated handoff boundaries, not only the isolated lane runs.
ROUTE_PORTABLE = (
    'tests/audio/test_res04_pcm_partitions.py',
    'tests/audio/test_res12_project_restore_close.py',
    'tests/citations/test_finish_label_integrity.py',
    'tests/citations/test_res11_visible_printed_label.py',
    'tests/storage/test_pending_backup.py',
    'tests/ingest/test_res10_existing_asset_inventory_bound.py',
    'tests/reader/test_pronunciation_worker_contract.py',
    'tests/ui/test_transcription_diarization.py',
)
ROUTE_WINDOWS_ONLY = (
    'tests/audio/test_recording.py',
    'tests/audio/test_res01_omnivoice_avx2_guard.py',
)


def _active_route_commands(section):
    return [line.split() for line in section.splitlines()
            if line.lstrip().startswith('python -B scripts/ci_check.py ')]


def test_route_admission_ignores_commented_commands():
    section = ('          # python -B scripts/ci_check.py tests/hidden.py\n'
               '          python -B scripts/ci_check.py tests/active.py\n')
    assert _active_route_commands(section) == [
        ['python', '-B', 'scripts/ci_check.py', 'tests/active.py']]


@pytest.mark.parametrize('job', ['windows-source', 'linux-retention'])
def test_current_integrated_route_selection(job):
    source = WORKFLOW.read_text(encoding='utf-8')
    section = source.split('  ' + job + ':\n', 1)[1]
    section = re.split(r'(?m)^  [\w-]+:\s*$', section, maxsplit=1)[0]
    commands = _active_route_commands(section)
    for selector in (*ROUTE_PORTABLE, *ROUTE_WINDOWS_ONLY):
        expected = int(selector in ROUTE_PORTABLE or job == 'windows-source')
        selected = [cmd for cmd in commands if selector in cmd]
        assert len(selected) == expected, selector
        for command in selected:
            assert command.count(selector) == 1
            assert '--allow-loopback' not in command
