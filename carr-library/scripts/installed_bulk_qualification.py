"""Run the complete installed bulk in two owned, isolated pytest workers.

The six reviewed headless modules run in B in original selector order.
Every other occurrence, including duplicates, stays in A. This script creates
no new execution budget: the calling step supplies its existing UTC deadline.
The unified source retains both accepted selector populations and the receiver's
stricter 3600-second maximum. The historical canonical count pins below are not
an acceptance receipt for a newer receiver: rebind them only from the frozen
final candidate's actual collection and installed-file inventory.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
CLEANUP_RESERVE_SECONDS = 60
# Historical exact canonical Windows collection; final candidate rebinding and
# actual source/installed execution remain required.
EXPECTED_PYTHON_FILES = 489
EXPECTED_CASES = {'A': 7332, 'B': 173}
EXPECTED_TOTAL = 7505
MAX_TEXT_BYTES = 16 * 1024 * 1024
WORKER_B = (
    'tests/audio/test_media_conversion.py',
    'tests/storage/test_media_conversion_backup.py',
    'tests/audio/test_measured_book_audio.py',
    'tests/audio/test_publication_cleanup.py',
    'tests/audio/test_book_batch.py',
    'tests/audio/test_res03_book_error_receipts.py',
)
ORIGINAL_OPTIONS = ['-o', 'addopts=', '-o', 'pythonpath=', '-o', 'xfail_strict=true', '--import-mode=importlib', '--junitxml=ci-results/full-bundle-workflows.xml']
BASE_SELECTORS = ['tests/e2e/test_research_search_cli.py::test_legacy_pipe_json_preserves_unicode_library_and_exact_source', 'tests/e2e/test_semantic_runtime.py', 'tests/e2e/test_import_worker.py', 'tests/e2e/test_import_batches_ocr.py', 'tests/e2e/test_notebook_research_workflow.py', 'tests/e2e/test_epub_import.py', 'tests/e2e/test_extended_document_workflows.py', 'tests/reader/test_ebook_reader.py', 'tests/e2e/test_catalog_insights_workflow.py', 'tests/e2e/test_academic_workflows.py', 'tests/e2e/test_academic_workflow.py', 'tests/e2e/test_academic_document_export.py', 'tests/e2e/test_result_presentation.py', 'tests/e2e/test_advanced_research_search.py', 'tests/search/test_advanced_search.py', 'tests/search/test_source_pagination.py', 'tests/search/test_federated_pagination.py', 'tests/e2e/test_search_pages_cli.py', 'tests/ui/test_search_paging.py', 'tests/ingest/test_scan_pagination.py', 'tests/e2e/test_import_scan_pages.py', 'tests/storage/test_scan_pages_backup.py', 'tests/ui/test_import_scan_pages.py', 'tests/ingest/test_streamed_text.py', 'tests/ingest/test_streamed_ingest.py', 'tests/citations/test_streamed_text_attestation.py', 'tests/reader/test_streamed_source_view.py', 'tests/ui/test_source_launch.py', 'tests/ui/test_source_open_handler.py', 'tests/e2e/test_streamed_source_import.py', 'tests/storage/test_streamed_source_backup.py', 'tests/e2e/test_streamed_import_cli.py', 'tests/ui/test_streamed_import.py', 'tests/ui/test_academic_actions.py', 'tests/ui/test_academic_library_dialog.py', 'tests/ui/test_catalog_tools_dialog.py', 'tests/ui/test_reading_desk_actions.py', 'tests/ui/test_import_center.py', 'tests/ui/test_academic_export_handler.py', 'tests/ui/probe_catalog_insights_actions.py', 'tests/e2e/test_import_worker_publication.py']
CONTENTS_SUITES = ['tests/reader/test_ebook_contents.py',
                  'tests/test_installed_setup.py',
                  'tests/ui/test_engine_settings.py',
                  'tests/e2e/test_desktop_preferences.py',
                  'tests/ui/test_res13_interface_language_dialog.py',
                  'tests/audio/test_res03_receipt_provenance.py',
                  'tests/audio/test_collection_import_modes.py',
                  'tests/packaging/test_ocr_language_detector_inventory.py',
                  'tests/test_transcription_receipt.py',
                  'tests/test_transcription_service.py',
                  'tests/test_res07_runtime_finalization.py',
                  'tests/test_res07_timing_cancellation.py',
                  'tests/test_transcription_subtitles.py',
                  'tests/test_transcription_subtitle_safety.py',
                  'tests/test_transcription_terminal_diagnostics.py',
                  'tests/ui/test_transcription_dialog_language.py',
                  'tests/ui/test_transcription_subtitle_editor.py',
                  'tests/test_transcription_diarization.py',
                  'tests/ui/test_transcription_diarization.py',
                  'tests/packaging/test_nemo_diarization_package.py',
                  'tests/audio/test_model_manifest.py',
                  'tests/test_transcription_cli.py',
                  'tests/test_transcription_exports.py',
                  'tests/storage/test_transcription_backup.py',
                  'tests/storage/test_legacy_transcription_recovery.py',
                  'tests/ui/test_legacy_transcription_recovery.py',
                  'tests/ui/test_transcription_dialog.py',
                  'tests/e2e/test_epub_library.py', 'tests/e2e/test_epub_reading_desk.py',
                  'tests/reader/test_narration.py', 'tests/ui/test_narration_editor.py',
                  'tests/ui/test_save_all.py',
                  'tests/ui/test_save_all_current_drafts.py',
                  'tests/ui/test_shared_progress.py',
                  'tests/ui/test_operation_progress.py',
                  'tests/ui/test_res13_job_control_state.py',
                  'tests/e2e/test_import_progress.py',
                  'tests/ui/test_productivity.py', 'tests/storage/test_backup_reading_state.py',
                  'tests/storage/test_backup_source_binding_review.py',
                  'tests/extract/test_ocr_languages.py', 'tests/ui/test_ocr_language_dialog.py',
                  'tests/extract/test_ocr_model_catalog.py', 'tests/extract/test_ocr_model_cli.py',
                  'tests/extract/test_ocr_model_store.py', 'tests/extract/test_managed_ocr.py',
                  'tests/extract/test_ocr_runtime.py::test_unreadable_directory_rejects_entire_inventory',
                  'tests/extract/test_ocr_runtime.py::test_empty_directory_inventory_has_a_bound',
                  'tests/extract/test_ocr_runtime.py::test_directory_inventory_checks_budget_between_entries',
                  'tests/e2e/test_managed_ocr_import.py',
                  'tests/ingest/test_import_metadata_shape.py',
                  'tests/ui/test_ocr_selection.py', 'tests/ui/test_ocr_model_manager.py',
                  'tests/acquisition/test_providers.py',
                  'tests/acquisition/test_acquisition_security.py',
                  'tests/acquisition/test_acquisition_workflow.py',
                  'tests/acquisition/test_acquisition_cli.py',
                  'tests/ui/test_native_acquisition.py',
                  'tests/extract/test_ocr_packs.py',
                  'tests/audio/test_audio_backup.py',
                  'tests/audio/test_res12_chunk_rollback_owner.py',
                  'tests/audio/test_res12_chunk_rollback_primary.py',
                  'tests/audio/test_res12_manifest_close.py',
                  'tests/storage/test_res12_backup_writer_close.py',
                  'tests/audio/test_managed_projects.py',
                  'tests/audio/test_canonical_project_import.py',
                  'tests/ui/test_legacy_studio_import.py',
                  'tests/audio/test_audio_signal_measurements.py',
                  'tests/audio/test_extended_effects.py',
                  'tests/audio/test_clips.py',
                  'tests/ui/test_audio_clips.py',
                  'tests/reader/test_live_speech.py',
                  'tests/reader/test_res02_long_language_route.py',
                  'tests/ui/test_live_reading.py',
                  'tests/ui/test_media_overlay.py',
                  'tests/reader/test_publication_state.py',
                  'tests/reader/test_appearance.py',
                  'tests/ui/test_reader_appearance.py',
                  'tests/reader/test_pacing.py',
                  'tests/reader/test_book_source.py',
                  'tests/reader/test_speech_normalization.py',
                  'tests/ui/test_speech_preparation.py',
                  'tests/ui/test_speech_preparation_hooks.py',
                  'tests/ui/test_paced_reading.py',
                  'tests/ui/test_paced_reader_hooks.py',
                  'tests/storage/test_incremental_backup.py',
                  'tests/storage/test_incremental_backup_cli.py',
                  'tests/ui/test_incremental_backup_dialog.py',
                  'tests/sync/test_vault.py',
                  'tests/sync/test_service_commit_boundaries.py',
                  'tests/spelling/test_component.py',
                  'tests/spelling/test_spellcheck.py',
                  'tests/spelling/test_session.py',
                  'tests/spelling/test_handlers.py',
                  'tests/spelling/test_reader_hook.py',
                  'tests/storage/test_live_reading_backup.py',
                  'tests/storage/test_optional_backup_roots.py',
                  'tests/audio/test_effect_editing.py',
                  'tests/audio/test_master_effects.py',
                  'tests/reader/test_media_overlay.py',
                  'tests/audio/test_playback_processing.py',
                  'tests/audio/test_playback_configuration.py',
                  'tests/ui/test_playback_controls.py',
                  'tests/reader/test_live_playback_controls.py',
                  'tests/reader/test_recorded_playback_controls.py',
                  'tests/audio/test_recording_controls.py',
                  'tests/ui/test_recording_dialog.py::test_pause_request_is_not_acknowledged_until_actual_worker_notice',
                  'tests/audio/test_recording_monitor.py',
                  'tests/audio/test_playback_devices.py',
                  'tests/ui/test_reader_playback_controls.py',
                  'tests/audio/test_media_conversion.py',
                  'tests/storage/test_media_conversion_backup.py',
                  'tests/ui/test_media_conversion.py',
                  'tests/audio/test_clip_input_ownership.py',
                  'tests/audio/test_clip_consolidation.py',
                  'tests/ui/test_audio_effect_editing.py',
                  'tests/storage/test_backup_unified_audio.py',
                  'tests/storage/test_backup_content_revalidation.py',
                  'tests/citations/test_csl.py',
                  'tests/citations/test_custom_csl.py',
                  'tests/citations/test_documents.py',
                  'tests/citations/test_bibliography_workbench.py',
                  'tests/research/test_academic_editions.py',
                  'tests/storage/test_academic_edition_backup.py',
                  'tests/storage/test_res11_bibliographic_edition_compat.py',
                  'tests/ui/test_res11_academic_edition.py',
                  'tests/citations/test_custom_workbench.py',
                  'tests/citations/test_csl_contexts.py',
                  'tests/ui/test_citation_styles_jobs.py',
                  'tests/reader/test_export_no_clobber.py',
                  'tests/reader/test_export_change_time.py',
                  'tests/reader/test_export_publication_boundary.py',
                  'tests/reader/test_export_reconciliation.py',
                  'tests/storage/test_pending_backup.py',
                  'tests/storage/test_complete_pending_backup.py',
                  'tests/storage/test_canonical_common_backup.py',
                  'tests/storage/test_backup_pending_integration.py',
                  'tests/storage/test_pending_backup_ocr.py',
                  'tests/assistant/test_local_llm.py',
                  'tests/assistant/test_execution_deadline.py',
                  'tests/assistant/test_translation.py',
                  'tests/assistant/test_translation_structure.py',
                  'tests/ui/test_translation_structure.py',
                  'tests/test_translation_cli.py',
                  'tests/storage/test_translation_structure_backup.py',
                  'tests/test_open_existing_library.py',
                  'tests/assistant/test_workflow_templates.py',
                  'tests/assistant/test_workflow_template_handlers.py',
                  'tests/assistant/test_transcription_tool.py',
                  'tests/audio/test_book_cli.py',
                  'tests/audio/test_managed_playback_queue.py',
                  'tests/storage/test_legacy_playlist_backup.py',
                  'tests/audio/test_legacy_playlist.py',
                  'tests/ui/test_legacy_playlist_controls.py',
                  'tests/storage/test_legacy_playlist_acceptance.py',
                  'tests/ui/test_managed_playback_queue.py',
                  'tests/ui/test_measured_book_dialog.py',
                  'tests/ingest/test_large_source_profiles.py',
                  'tests/storage/test_large_source_backup.py',
                  'tests/e2e/test_large_import_cli.py',
                  'tests/e2e/test_large_source_fixture.py',
                  'tests/ui/test_large_source_import.py',
                  'tests/ui/test_backup_capacity.py',
                  'tests/audio/test_measured_book_audio.py',
                  'tests/audio/test_publication_cleanup.py',
                  'tests/audio/test_book_duration_cli.py',
                  'tests/audio/test_book_plans.py',
                  'tests/storage/test_book_audio_backup.py',
                  'tests/ui/test_book_batch_dialog.py',
                  'tests/conversion/test_calibre_selection.py',
                  'tests/conversion/test_calibre_process_ownership.py',
                  'tests/assistant/test_typed_local_tools.py',
                  'tests/assistant/test_scheduling.py',
                  'tests/assistant/test_scheduling_cli.py',
                  'tests/assistant/test_scheduling_handlers.py',
                  'tests/storage/test_scoped_locator_capacity.py',
                  'tests/packaging/test_library_corpus_benchmark.py',
                  'tests/audio/test_book_batch.py',
                  'tests/e2e/test_google_translation_gateway.py',
                  'tests/ui/test_translation_dialog.py',
                  'tests/ui/test_api_connections_locale.py',
                  'tests/test_delivery_contract.py',
                  'tests/ui/test_export_destination_approval.py',
                  'tests/citations/test_regeneration.py',
                  'tests/conversion/test_conversion.py',
                  'tests/conversion/test_selected_adapters.py',
                  'tests/conversion/test_office_selection.py',
                  'tests/audio/test_publication_fsync.py',
                  'tests/audio/test_res12_chunk_rollback_owner.py',
                  'tests/audio/test_res12_chunk_rollback_primary.py',
                  'tests/conversion/test_selected_adapters_native.py::test_real_existing_ocr_bridge_reads_every_selected_image_frame',
                  'tests/conversion/test_selected_adapters_native.py::test_cancel_settles_existing_ocr_family_before_removing_its_private_files',
                  'tests/storage/test_legacy_ui_preferences.py',
                  'tests/ingest/test_worker_publication_boundary.py',
                  'tests/conversion/test_conversion_ui.py',
                  'tests/search/test_semantic_cache.py',
                  'tests/search/test_semantic_cache_boundary.py',
                  'tests/audio/test_res03_book_error_receipts.py',
                  'tests/audio/test_res01_named_openvoice_output_authority.py',
                  'tests/audio/test_media_verification_coherence.py',
                  'tests/assistant/test_resume_control_ownership.py']
ORIGINAL_SELECTION_SHA256 = 'adceb62034b2963df654e543a9bd0304a59770000d985edef00dedad3269c9f4'
BOOK_SELECTION_SHA256 = '6b7dceaae6bff20f4cd624276185526b8fa663381bfab282977617f6a47d6ea8'
CANONICAL_SELECTION_SHA256 = '0d1b69c208381937f0724f7ff4c3e3b9213b0356e0b50762d44d7e4fe91ff6df'
COMPOSITION_SELECTION_SHA256 = '3832182cbea4cadbf6d5cfa0ef699b52edc4f0a95834ace2b7f42cc54997314a'
COMPOSITION_SUITES = ('tests/audio/test_media_verification_coherence.py',
                      'tests/assistant/test_resume_control_ownership.py')
EXPANDED_SELECTION_SHA256 = 'a240c779d4db3f3b6d6c66090d94f25338f181a17e0ee5b40214819c2de2073d'
FINAL_ADDITIONAL_SUITES = ('tests/storage/test_incremental_media_cancellation.py',)
FINAL_SELECTION_SHA256 = 'b6779ab1d2173454132dbf67f5176cdf043369d8a3c5d9aef21ea93a9d49d506'


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def write_json(path, value):
    raw = (json.dumps(value, ensure_ascii=True, indent=2) + '\n').encode('utf-8')
    require(len(raw) <= MAX_TEXT_BYTES, 'Bulk evidence exceeded its finite text bound.')
    temporary = path.with_name(path.name + '.writing')
    with temporary.open('xb') as stream:
        stream.write(raw)
    temporary.replace(path)


def read_json(path):
    require(path.stat().st_size <= MAX_TEXT_BYTES, 'Oversized bulk evidence.')
    return json.loads(path.read_bytes())


def tooling():
    path = ROOT / 'scripts/ci_check.py'
    spec = importlib.util.spec_from_file_location('_installed_bulk_ci_check', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    require(module.ROOT == ROOT, 'Required-suite owner came from another checkout.')
    return module


def partition(original_arguments):
    require(list(original_arguments) == [*ORIGINAL_OPTIONS, *BASE_SELECTORS],
            'The original installed pytest arguments changed.')
    selectors = [*BASE_SELECTORS, *CONTENTS_SUITES]
    require(len(selectors) == 242 and len(set(selectors)) == 240 and
            len({entry.split('::')[0] for entry in selectors}) == 237,
            'The complete original selector inventory changed.')
    require(selectors[-3] == 'tests/audio/test_res01_named_openvoice_output_authority.py'
            and selectors[-2:] == list(COMPOSITION_SUITES),
            'A mandatory full canonical or composition module changed or moved.')
    original_digest = hashlib.sha256(('\n'.join(selectors[:-4]) + '\n').encode()).hexdigest()
    require(original_digest == ORIGINAL_SELECTION_SHA256, 'An original selector occurrence changed.')
    book_digest = hashlib.sha256(('\n'.join(selectors[:-3]) + '\n').encode()).hexdigest()
    require(book_digest == BOOK_SELECTION_SHA256, 'The complete Book receipt selector prefix changed.')
    canonical_digest = hashlib.sha256(('\n'.join(selectors[:-2]) + '\n').encode()).hexdigest()
    require(canonical_digest == CANONICAL_SELECTION_SHA256, 'A canonical selector occurrence changed.')
    composition = [*selectors[:-3], *selectors[-2:]]
    composition_digest = hashlib.sha256(('\n'.join(composition) + '\n').encode()).hexdigest()
    require(composition_digest == COMPOSITION_SELECTION_SHA256,
            'A composition selector occurrence changed.')
    digest = hashlib.sha256(('\n'.join(selectors) + '\n').encode()).hexdigest()
    require(digest == EXPANDED_SELECTION_SHA256, 'The complete selector inventory changed.')
    # Keep every original occurrence and digest intact; append only the exact
    # final media-backup cancellation module admitted by the receiver union.
    require(FINAL_ADDITIONAL_SUITES == ('tests/storage/test_incremental_media_cancellation.py',),
            'The finite final receiver extension changed.')
    selectors.extend(FINAL_ADDITIONAL_SUITES)
    final_digest = hashlib.sha256(('\n'.join(selectors) + '\n').encode()).hexdigest()
    require(final_digest == FINAL_SELECTION_SHA256,
            'The final complete selector inventory changed.')
    plans = {name: [] for name in EXPECTED_CASES}
    for index, selector in enumerate(selectors):
        plans['B' if selector in WORKER_B else 'A'].append((index, selector))
    require([item[1] for item in plans['B']] == list(WORKER_B),
            'The six headless modules are missing, duplicated, or reordered.')
    require(len(plans['A']) == 237 and len(plans['B']) == 6,
            'The worker selector occurrence counts changed.')
    require(sorted(plans['A'] + plans['B']) == list(enumerate(selectors)),
            'A selector was lost or duplicated while partitioning.')
    return plans


def remaining_deadline(deadline_ms, *, wall_now=None, monotonic_now=None):
    wall_now = time.time() if wall_now is None else wall_now
    monotonic_now = time.monotonic() if monotonic_now is None else monotonic_now
    require(type(deadline_ms) is int, 'The step deadline must be integer UTC milliseconds.')
    remaining = deadline_ms / 1000 - wall_now
    require(math.isfinite(remaining) and CLEANUP_RESERVE_SECONDS < remaining <= 3600,
            'The original step deadline has no execution and cleanup time remaining.')
    return monotonic_now + remaining - CLEANUP_RESERVE_SECONDS, remaining


def identity(ci, bundle):
    import importlib
    require(sys.flags.isolated and sys.dont_write_bytecode,
            'Installed workers require the original -I -B invocation.')
    require(Path(sys.prefix).samefile(bundle / '.venv'), 'Worker prefix is not the selected install.')
    require(Path(sys.executable).samefile(bundle / '.venv/Scripts/python.exe'),
            'Worker did not use the selected installed Python.')
    selected = {}
    for name in ('carr_library', 'bootstrap'):
        module = importlib.import_module(name)
        selected[name] = Path(module.__file__).resolve(strict=True).parent
        require(selected[name].is_relative_to(bundle / '.venv'), 'Source-shadowed installed package.')
    namespace = {}
    exec(compile(ci.INSTALLED_IDENTITY, str(ROOT / 'scripts/ci_check.py'), 'exec'), namespace)
    count = namespace['verify_packaged_python'](ROOT, selected)
    require(count == EXPECTED_PYTHON_FILES, 'The exact installed Python inventory changed.')
    return {'python_files': count, 'packages': {key: str(value) for key, value in selected.items()},
            'executable': sys.executable, 'prefix': sys.prefix,
            'utf8_mode': sys.flags.utf8_mode, 'default_encoding': __import__('locale').getencoding()}


def selector_matches(nodeid, selector):
    return nodeid == selector or nodeid.startswith(selector + '::') or nodeid.startswith(selector + '[')


class CompleteCollection:
    """Retain parent phases and typed subreports for each collected occurrence."""
    def __init__(self, directory, selectors, expected):
        self.directory, self.selectors, self.expected = directory, selectors, expected
        self.collected, self.completed = [], []
        self.current = None
        self.adverse = []
        self.started = time.monotonic()
        self.events = (directory / 'test-events.jsonl').open('x', encoding='utf-8', newline='\n')

    def event(self, row):
        self.events.write(json.dumps(row, ensure_ascii=True, separators=(',', ':')) + '\n')
        self.events.flush()
        require(self.events.tell() <= MAX_TEXT_BYTES, 'Test observations exceeded their bound.')

    def reject(self, reason, details=None):
        self.adverse.append(reason)
        marker = self.directory / 'failure.json'
        if not marker.exists():
            write_json(marker, {'status': 'FAIL', 'reason': reason, 'details': details})

    def pytest_collectreport(self, report):
        if report.failed or report.skipped:
            self.reject('Collection did not complete without errors/skips.', str(report.longrepr))

    def pytest_deselected(self, items):
        if items:
            self.reject('Unexpected deselection.', [item.nodeid for item in items])

    def pytest_collection_finish(self, session):
        # The same pytest implementation writes JUnit names. Retain its own
        # mapping so parameters containing dots/colons cannot hide a mismatch.
        from _pytest.junitxml import mangle_test_address
        for item in session.items:
            names = mangle_test_address(item.nodeid)
            self.collected.append({'nodeid': item.nodeid,
                                   'classname': '.'.join(names[:-1]), 'name': names[-1]})
        write_json(self.directory / 'collection.json', self.collected)
        okay = (len(self.collected) == self.expected and
                all(any(selector_matches(row['nodeid'], selector) for selector in self.selectors)
                    for row in self.collected) and
                all(any(selector_matches(row['nodeid'], selector) for row in self.collected)
                    for selector in self.selectors))
        if not okay:
            self.reject('The complete selected collection differs from its declared worker scope.')
            raise RuntimeError('Installed bulk collection is incomplete or contains another selection.')

    def pytest_runtest_logstart(self, nodeid, location):
        index = len(self.completed)
        require(self.current is None and index < len(self.collected) and
                self.collected[index]['nodeid'] == nodeid,
                'Test execution differs from the retained collection order.')
        self.current = {'nodeid': nodeid, 'phases': {}, 'durations': {}, 'subtests': []}

    def pytest_runtest_logreport(self, report):
        require(self.current is not None and self.current['nodeid'] == report.nodeid,
                'A test report has no matching collected occurrence.')
        # Pytest 9 emits additional call-labelled SubtestReport objects for
        # unittest.subTest and its native subtests fixture. These belong to
        # their active parent; they do not consume the parent's call phase.
        from _pytest.subtests import SubtestReport
        if isinstance(report, SubtestReport):
            require(report.when == 'call', 'A subtest reported an unknown phase.')
            subtest = {'nodeid': report.nodeid, 'phase': report.when,
                       'outcome': report.outcome, 'duration': report.duration,
                       'wasxfail': hasattr(report, 'wasxfail'),
                       'context': report._sub_test_description()}
            self.current['subtests'].append(subtest)
            if report.outcome != 'passed' or hasattr(report, 'wasxfail'):
                self.reject('A selected subtest reported failure/error/skip/XFAIL/XPASS.', {
                    **subtest, 'traceback': str(report.longrepr)})
            return
        require(report.when in ('setup', 'call', 'teardown') and
                report.when not in self.current['phases'], 'Repeated or unknown test phase.')
        self.current['phases'][report.when] = report.outcome
        self.current['durations'][report.when] = report.duration
        if report.outcome != 'passed' or hasattr(report, 'wasxfail'):
            self.reject('A selected test reported failure/error/skip/XFAIL/XPASS.', {
                'nodeid': report.nodeid, 'phase': report.when, 'outcome': report.outcome,
                'wasxfail': getattr(report, 'wasxfail', None), 'traceback': str(report.longrepr)})

    def pytest_runtest_logfinish(self, nodeid, location):
        require(self.current is not None and self.current['nodeid'] == nodeid,
                'Test completion has no matching start.')
        self.completed.append(self.current)
        self.event(self.current)
        self.current = None

    def finish(self, exit_code):
        self.events.close()
        result = {'pytest_exit': int(exit_code), 'collected': len(self.collected),
                  'completed': len(self.completed), 'adverse': self.adverse,
                  'elapsed_seconds': time.monotonic() - self.started,
                  'cases': self.completed}
        write_json(self.directory / 'execution.json', result)
        validate_execution(self.collected, result, self.expected)
        return result


def validate_execution(collection, result, expected):
    require(result['pytest_exit'] == 0 and not result['adverse'],
            'Pytest failed or reported an adverse outcome.')
    require(result['collected'] == result['completed'] == len(collection) == expected,
            'Collected and completed case counts differ.')
    cases = result['cases']
    require(len(cases) == expected, 'Incomplete completed-case inventory.')
    require([row['nodeid'] for row in collection] == [row['nodeid'] for row in cases],
            'Completed node occurrences differ from the collection.')
    require(all(row['phases'] == {'setup': 'passed', 'call': 'passed', 'teardown': 'passed'}
                for row in cases), 'A case did not pass all three phases.')
    require(all(isinstance(row.get('subtests'), list) for row in cases),
            'A case has no complete subtest observation list.')
    for case in cases:
        require(all(isinstance(row, dict) and row.get('nodeid') == case['nodeid'] and
                    row.get('phase') == 'call' and row.get('outcome') == 'passed' and
                    row.get('wasxfail') is False for row in case['subtests']),
                'A subtest is adverse or belongs to another parent occurrence.')


def checked_junit(path, collection, execution=None):
    require(0 < path.stat().st_size <= MAX_TEXT_BYTES, 'JUnit is missing, empty, or oversized.')
    root = ET.parse(path).getroot()
    require(root.tag in ('testsuites', 'testsuite'), 'Unexpected JUnit root.')
    cases = list(root.iter('testcase'))
    require(len(cases) == len(collection), 'JUnit differs from complete collection.')
    require(not any(case.find(tag) is not None for case in cases
                    for tag in ('failure', 'error', 'skipped')), 'JUnit contains an adverse outcome.')
    require(Counter((case.get('classname'), case.get('name')) for case in cases) ==
            Counter((row['classname'], row['name']) for row in collection),
            'JUnit case identities differ from collected occurrences.')
    suites = [root] if root.tag == 'testsuite' else list(root)
    require(suites and all(suite.tag == 'testsuite' for suite in suites), 'Unexpected JUnit suite.')
    # The pinned pytest 9 JUnit writer increments its suite statistics for
    # each passing subreport, while retaining one testcase per parent. Match
    # that original header to the independent execution ledger; never rewrite
    # XML or count subreports as additional collected tests.
    subtest_counts = [0] * len(collection)
    if execution is not None:
        validate_execution(collection, execution, len(collection))
        subtest_counts = [len(row['subtests']) for row in execution['cases']]
    remaining = {}
    for row, count in zip(collection, subtest_counts):
        remaining.setdefault((row['classname'], row['name']), []).append(count)
    for suite in suites:
        parents = list(suite.iter('testcase'))
        subreports = 0
        for case in parents:
            occurrences = remaining.get((case.get('classname'), case.get('name')), [])
            require(occurrences, 'JUnit has an unmatched parent occurrence.')
            subreports += occurrences.pop(0)
        require(int(suite.get('tests', '-1')) == len(parents) + subreports and
                all(int(suite.get(key, '-1')) == 0 for key in ('failures', 'errors', 'skipped')),
                'JUnit suite totals differ from observed parent/subtest outcomes.')
    require(not any(remaining.values()), 'JUnit omitted a recorded parent occurrence.')
    return suites


def validate_plan(plan, directory):
    partitions = partition(plan['original_arguments'])
    name = plan['worker']
    require(name in EXPECTED_CASES, 'Unknown installed bulk worker.')
    expected = [[index, selector] for index, selector in partitions[name]]
    require(plan['occurrences'] == expected and plan['selectors'] == [row[1] for row in expected]
            and plan['expected_cases'] == EXPECTED_CASES[name], 'Worker selection differs from its exact partition.')
    arguments = plan['pytest_arguments']
    original_options = [('--junitxml=' + str(directory / 'junit.xml')) if item.startswith('--junitxml=')
                        else item for item in ORIGINAL_OPTIONS]
    require(arguments[:len(original_options)] == original_options,
            'Original pytest policy options changed.')
    tail = arguments[len(original_options):]
    require(len(tail) == 4 + len(plan['selectors']) and tail[0] == '--basetemp' and
            tail[2] == '-o' and tail[3].startswith('cache_dir=') and
            tail[4:] == plan['selectors'], 'Worker isolation options or selector order changed.')
    base = Path(tail[1]).resolve()
    cache = Path(tail[3].removeprefix('cache_dir=')).resolve()
    require(base.name == 'pytest' and cache.name == 'cache' and base.parent == cache.parent and
            base.parent.name == name, 'Worker temporary/cache roots are not isolated by worker.')


def worker(plan_path):
    plan = read_json(plan_path)
    directory = plan_path.parent
    validate_plan(plan, directory)
    ci = tooling()
    bundle = Path(plan['bundle']).resolve(strict=True)
    before = identity(ci, bundle)
    write_json(directory / 'installed-before.json', before)
    policy = CompleteCollection(directory, plan['selectors'], plan['expected_cases'])
    try:
        _original_installed_run(plan, policy)
        after = identity(ci, bundle)
        require(before == after, 'Installed worker origin or Python inventory changed.')
        write_json(directory / 'installed-after.json', after)
        checked_junit(directory / 'junit.xml', policy.collected,
                      read_json(directory / 'execution.json'))
        write_json(directory / 'result.json', {'status': 'PASS', 'worker': plan['worker'],
                   'cases': len(policy.completed), 'installed_python_files': EXPECTED_PYTHON_FILES,
                   'native_dll_paths': 'PASS'})
    except BaseException as exc:
        policy.reject('Worker did not complete its original installed/native checks.',
                      ''.join(traceback.format_exception(exc)))
        raise
    finally:
        if not policy.events.closed:
            policy.events.close()


def _original_installed_run(plan, policy):
    import ctypes, json, os, pathlib, sys
    from ctypes import wintypes
    import carr_library
    from carr_library.native_runtime import activate_bundled_runtime
    root = pathlib.Path(plan['bundle']).resolve()
    # Tests that invoke the actual CLI use only the selected bundle's engine
    # and model directory. This environment change is confined to this child.
    os.environ['PATH'] = str(root / 'ocr') + os.pathsep + os.environ.get('PATH', '')
    os.environ['TESSDATA_PREFIX'] = str(root / 'ocr' / 'tessdata')
    assert pathlib.Path(carr_library.__file__).resolve().is_relative_to(root / '.venv')
    manifest = json.loads((root / 'bundle-manifest.json').read_text())
    assert manifest['bundled_model'] and manifest['bundled_ocr'] and manifest['bundled_native_runtime']
    runtime_handle = activate_bundled_runtime(bundle_root=root)
    assert runtime_handle is not None
    import carr_library.acquisition.service, carr_library.acquisition.transport
    import carr_library.acquisition.providers, carr_library.ui.acquisition_dialog
    for component in (carr_library.acquisition.service, carr_library.acquisition.transport,
                      carr_library.acquisition.providers, carr_library.ui.acquisition_dialog):
        assert pathlib.Path(component.__file__).resolve().is_relative_to(root / '.venv')
    import carr_library.extract.ocr_runtime
    assert pathlib.Path(carr_library.extract.ocr_runtime.__file__).resolve().is_relative_to(root / '.venv')
    import importlib
    streamed_modules = ('carr_library.ingest.worker', 'carr_library.audio.jobs',
                        'carr_library.ui.job_control_state',
                        'carr_library.ingest.streamed_text', 'carr_library.ingest.streamed_ingest',
                        'carr_library.citations.streamed_text_attestation', 'carr_library.streamed_import_cli',
                        'carr_library.pending_backup', 'carr_library.ui.import_center',
                        'carr_library.reader.source_file', 'carr_library.ui.source_launch',
                        'carr_library.reader.appearance', 'carr_library.ui.reader_appearance',
                        'carr_library.reader.pacing', 'carr_library.ui.paced_reading',
                        'carr_library.reader.book_source',
                        'carr_library.assistant.translation_structure', 'carr_library.translation_cli',
                        'carr_library.assistant.translation_local',
                        'carr_library.audio.book_cli', 'carr_library.audio.measured_audio',
                        'carr_library.audio.playlist', 'carr_library.ui.playback_queue',
                        'carr_library.assistant.templates', 'carr_library.ui.assistant_templates',
                        'carr_library.assistant.transcription', 'carr_library.assistant.transcription_model',
                        'carr_library.ingest.source_profiles', 'carr_library.backup_capacity',
                        'carr_library.ui.backup_capacity', 'carr_library.large_import_cli',
                        'carr_library.ui.translation_sources',
                        'carr_library.audio.book_audio', 'carr_library.audio.book_batch',
                        'carr_library.audio.book_plan', 'carr_library.audio.book_store',
                        'carr_library.audio.book_export', 'carr_library.ui.book_batch_dialog',
                        'carr_library.conversion.calibre', 'carr_library.assistant.local_tools',
                        'carr_library.assistant.scheduling', 'carr_library.assistant.schedule_model',
                        'carr_library.reader.speech_normalization', 'carr_library.ui.speech_preparation',
                        'carr_library.transcription_cli', 'carr_library.transcription_exports',
                        'carr_library.transcription_diarization', 'carr_library.ui.transcription_diarization',
                        'carr_library.audio.playback_devices', 'carr_library.audio.recording_monitor',
                        'carr_library.legacy_transcription', 'carr_library.legacy_transcription_schema',
                        'carr_library.legacy_transcription_values', 'carr_library.ui.legacy_transcription',
                        'carr_library.audio.playback_processing', 'carr_library.ui.playback_controls',
                        'carr_library.reader.live_speech', 'carr_library.reader.media_overlay',
                        'carr_library.ui.live_reading', 'carr_library.ui.media_overlay_dialog',
                        'carr_library.incremental_backup', 'carr_library.incremental_backup_cli',
                        'carr_library.ui.incremental_backup_dialog', 'carr_library.sync.vault',
                        'carr_library.sync.service',
                        'bootstrap.vendor.cairn_extractors.hasher')
    for name in streamed_modules:
        component = importlib.import_module(name)
        assert pathlib.Path(component.__file__).resolve().is_relative_to(root / '.venv'), name
    print(json.dumps({'installed_package': True, 'source_commit': manifest['source_commit']}), flush=True)
    import pytest
    # Keep the shared workflow list intact while exercising the additive
    # contents reader in this same installed-package/native-runtime process.
    # Force both workers to load the existing private _1 DLL without loading a
    # model. Native activation alone does not import this dependency.
    import onnxruntime
    onnxruntime.disable_telemetry_events()
    status = pytest.main(plan['pytest_arguments'], plugins=[policy])
    policy.finish(status)
    if status:
        raise SystemExit(status)
    for name in streamed_modules:
        component = importlib.import_module(name)
        assert pathlib.Path(component.__file__).resolve().is_relative_to(root / '.venv'), name
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel.GetModuleHandleW.restype = wintypes.HMODULE
    kernel.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    kernel.GetModuleFileNameW.restype = wintypes.DWORD
    for name in ('msvcp140.dll', 'msvcp140_1.dll'):
        module = kernel.GetModuleHandleW(name)
        assert module, name + ' was not loaded by the native workflow'
        actual = ctypes.create_unicode_buffer(32768)
        length = kernel.GetModuleFileNameW(module, actual, len(actual))
        assert 0 < length < len(actual)
        assert pathlib.Path(actual.value).samefile(root / 'native-runtime' / 'bin' / name), name + ' loaded outside the private bundle'
    print(json.dumps({'status': 'PASS', 'private_native_dll_paths': 'PASS'}), flush=True)


def _open_log(path):
    return path.open('x+b')


def run_owned_workers(ci, jobs, deadline, evidence, ownership=None):
    """Stop both workers on failure; retain all resources until settlement.

    This is deliberately fail-fast after an actual adverse report. Partial
    observations remain evidence, never a successful merged qualification.
    """
    require(len(jobs) == 2 and [job['worker'] for job in jobs] == ['A', 'B'],
            'Exactly the two fixed installed bulk workers are admitted.')
    owner = ci._process_owner()
    ownership = {} if ownership is None else ownership
    ownership.update(families_quiescent=False, records=[])
    records = ownership['records']
    primary, cleanup_errors = None, {}
    started = time.monotonic()

    def remember(label, exc):
        # Cleanup may have to wait for a retained family. Keep its first
        # exception without accumulating unbounded duplicate diagnostics.
        if label not in cleanup_errors:
            cleanup_errors[label] = exc

    try:
        for job in jobs:
            require(time.monotonic() < deadline, 'The shared installed step budget is exhausted.')
            row = {'worker': job['worker'], 'process': None, 'output': None, 'errors': None,
                   'started': time.monotonic(), 'pid': None, 'exit_code': None,
                   'family_quiescent': False, 'command': job['command'], 'job': job}
            records.append(row)
            # Register before either open: a second-open failure still owns
            # and closes the first stream after all existing families settle.
            row['output'] = _open_log(job['directory'] / 'stdout.txt')
            row['errors'] = _open_log(job['directory'] / 'stderr.txt')
            row['process'] = owner.start_owned_process(job['command'], cwd=ROOT, env=job['env'],
                                                       stdout=row['output'], stderr=row['errors'])
            row['pid'] = row['process'].pid
        while True:
            pending = False
            for row in records:
                ci._check_process_logs((('stdout', row['output']), ('stderr', row['errors'])))
                if (row['job']['directory'] / 'failure.json').exists():
                    raise RuntimeError('Installed bulk worker ' + row['worker'] +
                                       ' retained a failure; both families will be stopped.')
                if row['exit_code'] is None:
                    code = row['process'].poll()
                    if code is None:
                        pending = True
                    else:
                        row['exit_code'] = code
                        owner.stop_owned_process(row['process'])
                        row['family_quiescent'] = bool(getattr(row['process'], '_carr_family_quiescent', False))
                        require(row['family_quiescent'], 'Exited worker family did not settle.')
                        row['elapsed_seconds'] = time.monotonic() - row['started']
                        require(code == 0, 'Installed bulk worker ' + row['worker'] + ' exited unsuccessfully.')
            if not pending:
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired('installed bulk: shared step deadline', time.monotonic() - started)
            time.sleep(min(ci.PROCESS_LOG_POLL_SECONDS, remaining))
    except BaseException as exc:
        primary = exc
    finally:
        # stop_owned_process already waits for retained cleanup. Also keep this
        # caller's streams/work alive if a future owner ever returns before its
        # quiescent flag: retry the SAME owner, never invent a second killer.
        while True:
            for row in records:
                process = row['process']
                if process is None or getattr(process, '_carr_family_quiescent', False):
                    row['family_quiescent'] = True
                    continue
                try:
                    owner.stop_owned_process(process)
                except BaseException as exc:
                    remember(row['worker'] + ' family stop', exc)
                row['family_quiescent'] = bool(getattr(process, '_carr_family_quiescent', False))
                if not row['family_quiescent']:
                    remember(row['worker'] + ' family unsettled', RuntimeError('Owned family cleanup is pending.'))
            if all(row['family_quiescent'] for row in records):
                ownership['families_quiescent'] = True
                break
            try:
                time.sleep(ci.PROCESS_LOG_POLL_SECONDS)
            except (KeyboardInterrupt, SystemExit) as exc:
                remember('retained family wait interruption', exc)
        for row in records:
            if row['process'] is not None:
                try:
                    row['exit_code'] = row['process'].poll()
                except BaseException as exc:
                    remember(row['worker'] + ' exit readback', exc)
            row['elapsed_seconds'] = time.monotonic() - row['started']
            for key, descriptor in (('output', 1), ('errors', 2)):
                stream = row[key]
                if stream is None:
                    continue
                try:
                    ci._check_process_logs(((key, stream),))
                except BaseException as exc:
                    remember(row['worker'] + ' ' + key + ' bound', exc)
                try:
                    ci._relay_process_log(stream, descriptor)
                except BaseException as exc:
                    remember(row['worker'] + ' ' + key + ' relay', exc)
                try:
                    stream.close()
                except BaseException as exc:
                    remember(row['worker'] + ' ' + key + ' close', exc)
        report = [{key: row.get(key) for key in ('worker', 'command', 'pid', 'exit_code',
                   'elapsed_seconds', 'family_quiescent')} for row in records]
        try:
            write_json(evidence / 'processes.json', report)
        except BaseException as exc:
            remember('process evidence retention', exc)
    for label, exc in cleanup_errors.items():
        if primary is None:
            primary = exc
        else:
            primary.add_note('Bulk ' + label + ' also failed: ' + repr(exc))
    if primary is not None:
        raise primary
    require(len(records) == 2 and all(row['exit_code'] == 0 for row in records),
            'Both required owned workers did not complete.')


def merge_results(evidence, destination, expected=EXPECTED_CASES):
    merged = ET.Element('testsuites')
    counts = {}
    for name, count in expected.items():
        directory = evidence / name
        collection = read_json(directory / 'collection.json')
        execution = read_json(directory / 'execution.json')
        validate_execution(collection, execution, count)
        result = read_json(directory / 'result.json')
        require(result == {'status': 'PASS', 'worker': name, 'cases': count,
                           'installed_python_files': EXPECTED_PYTHON_FILES, 'native_dll_paths': 'PASS'},
                'Worker did not finish installed identity and native-DLL checks.')
        require(read_json(directory / 'installed-before.json') ==
                read_json(directory / 'installed-after.json'), 'Installed worker identity changed.')
        for suite in checked_junit(directory / 'junit.xml', collection, execution):
            merged.append(suite)
        counts[name] = count
    require(sum(counts.values()) == sum(expected.values()), 'Combined case count differs.')
    require(not destination.exists(), 'Refusing to reuse an existing merged report.')
    temporary = destination.with_name(destination.name + '.writing')
    ET.ElementTree(merged).write(temporary, encoding='utf-8', xml_declaration=True)
    require(temporary.stat().st_size <= MAX_TEXT_BYTES, 'Merged JUnit exceeded its bound.')
    temporary.replace(destination)
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', type=Path)
    parser.add_argument('--deadline-ms', type=int)
    parser.add_argument('--work-root', type=Path)
    parser.add_argument('original', nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    require(type(EXPECTED_PYTHON_FILES) is int and EXPECTED_PYTHON_FILES > 0
            and all(type(value) is int and value > 0 for value in EXPECTED_CASES.values())
            and type(EXPECTED_TOTAL) is int and EXPECTED_TOTAL == sum(EXPECTED_CASES.values()),
            'The final source case and installed-file inventory is not bound.')
    if args.worker is not None:
        require(args.deadline_ms is None and args.work_root is None and not args.original,
                'Worker mode does not admit controller arguments.')
        worker(args.worker.resolve(strict=True))
        return 0
    original = args.original[1:] if args.original[:1] == ['--'] else args.original
    require(len(original) > 1 and args.work_root is not None, 'Original bundle and pytest arguments required.')
    bundle = Path(original[0]).resolve(strict=True)
    plans = partition(original[1:])
    deadline, remaining = remaining_deadline(args.deadline_ms)
    require(Path.cwd().resolve() == ROOT, 'Bulk qualification must use the exact source project cwd.')
    require(Path(sys.executable).samefile(bundle / '.venv/Scripts/python.exe'),
            'The controller requires the selected installed Python.')
    ci = tooling()
    evidence = ROOT / 'ci-results/installed-bulk-workers'
    evidence.mkdir()
    work = args.work_root.resolve(strict=True) / 'installed-bulk-workers'
    work.mkdir()
    final_report = ROOT / 'ci-results/full-bundle-workflows.xml'
    require(not final_report.exists(), 'A merged report already exists before this qualification.')
    jobs = []
    primary = None
    ownership = {'families_quiescent': True}
    try:
        write_json(evidence / 'deadline.json', {'step_deadline_utc_ms': args.deadline_ms,
                   'remaining_seconds_at_admission': remaining, 'reserved_seconds': CLEANUP_RESERVE_SECONDS,
                   'worker_budget_seconds': remaining - CLEANUP_RESERVE_SECONDS})
        for name, occurrences in plans.items():
            directory, temporary = evidence / name, work / name
            directory.mkdir()
            temporary.mkdir()
            (temporary / 'tmp').mkdir()
            options = [('--junitxml=' + str(directory / 'junit.xml')) if item.startswith('--junitxml=')
                       else item for item in ORIGINAL_OPTIONS]
            options += ['--basetemp', str(temporary / 'pytest'), '-o', 'cache_dir=' + str(temporary / 'cache')]
            selectors = [item[1] for item in occurrences]
            plan = {'worker': name, 'bundle': str(bundle), 'expected_cases': EXPECTED_CASES[name],
                    'occurrences': occurrences, 'selectors': selectors,
                    'pytest_arguments': [*options, *selectors], 'original_arguments': original[1:]}
            plan_path = directory / 'plan.json'
            write_json(plan_path, plan)
            env = dict(os.environ)
            for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH', 'PYTHONHOME'):
                env.pop(key, None)
            env.update(TMP=str(temporary / 'tmp'), TEMP=str(temporary / 'tmp'), TMPDIR=str(temporary / 'tmp'),
                       PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', ORT_DISABLE_TELEMETRY='1',
                       HF_HUB_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1')
            jobs.append({'worker': name, 'directory': directory, 'env': env,
                         'command': [sys.executable, '-I', '-B', str(Path(__file__).resolve()),
                                     '--worker', str(plan_path)]})
        run_owned_workers(ci, jobs, deadline, evidence, ownership)
        require(time.monotonic() < deadline, 'No shared execution budget remains for result validation.')
    except BaseException as exc:
        primary = exc
    finally:
        # An explicit admission guards deletion even if the owner changes.
        try:
            require(ownership['families_quiescent'], 'Retain bulk work until owned families settle.')
            shutil.rmtree(work)
        except BaseException as exc:
            if primary is None:
                primary = exc
            else:
                primary.add_note('Bulk private temporary cleanup also failed: ' + repr(exc))
    if primary is not None:
        try:
            write_json(evidence / 'result.json', {'status': 'FAIL', 'error': ''.join(traceback.format_exception(primary)),
                                               'merged_junit': 'NOT_CREATED'})
        except BaseException as retention_error:
            primary.add_note('Bulk failure evidence retention also failed: ' + repr(retention_error))
        raise primary
    try:
        counts = merge_results(evidence, final_report)
        require(sum(counts.values()) == EXPECTED_TOTAL,
                f'The complete installed total must be {EXPECTED_TOTAL}.')
        result = {'status': 'PASS', 'workers': counts, 'collected': EXPECTED_TOTAL,
                  'completed': EXPECTED_TOTAL, 'failed': 0, 'skipped': 0,
                  'deselected': 0, 'xfail': 0, 'xpass': 0, 'families_quiescent': True,
                  'installed_python_files_per_worker': EXPECTED_PYTHON_FILES}
        write_json(evidence / 'result.json', result)
    except BaseException as exc:
        merged_state = 'NOT_CREATED'
        try:
            final_report.unlink(missing_ok=True)
        except BaseException as removal_error:
            merged_state = 'WITHDRAWAL_FAILED_NOT_ACCEPTED'
            exc.add_note('Unaccepted combined JUnit removal also failed: ' + repr(removal_error))
        try:
            write_json(evidence / 'result.json', {'status': 'FAIL', 'merged_junit': merged_state,
                                               'error': ''.join(traceback.format_exception(exc))})
        except BaseException as retention_error:
            exc.add_note('Bulk final evidence retention also failed: ' + repr(retention_error))
        raise
    print(json.dumps(result), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
