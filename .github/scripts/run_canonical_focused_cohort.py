"""Run complete current source/installed cohorts through the original owned test runner.

No product code, test body, original required-suite policy or acceptance threshold
is changed. The six explicit historical POSIX cases remain collected and skipped.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
import traceback
import xml.etree.ElementTree as ET

PRODUCT = '90e20fd05691378d2badc6a046842095918cf933'
PRODUCT_TREE = '3a5acf720930845a8be53c6e40b0e833fbadea1f'
DRIVER_BLOB = '31dc0af937c946d2cca84ba129e4897b1713968d'
MODULES = json.loads('{"tests/assistant/test_res06_real_studio_production.py":"d5acc3204f20d79b4fdb29f814f3e3804712cbf0","tests/assistant/test_res06_render_stop_contract.py":"162a5d2b77207b9bbf24b9bedb5c6e264e65d211","tests/audio/test_clip_crossfade.py":"5f0c3ad22e59510b9b7c2f69c575d5a83ba007c3","tests/audio/test_dordiai_native_child.py":"8992da753b66357d1d13c902c8376476aaf7e963","tests/audio/test_engine_boundaries.py":"762d52231e2ff9568b6815b45ebc0125c80615e5","tests/audio/test_engine_profiles.py":"b62cdd1abc44ba987aa73ac411f3a2ac24c3d986","tests/audio/test_engine_registry_transaction.py":"10fdae75dbee50dbab0de41c7b502c5034fe0576","tests/audio/test_engines.py":"5dfa01be41e120b800f1bd2edd42f2612f056136","tests/audio/test_kx47_omnivoice.py":"ec35a1cf8cdce693da4e42387913bc42054417cd","tests/audio/test_local_setup_runtime.py":"b2c1440e43017170de820ca88e9c14ca2bdd0dd2","tests/audio/test_model_manifest.py":"8e950bf86c48858250fac5cdb33f70b65f12d4ed","tests/audio/test_omnivoice_avx2_admission.py":"c0f61846f31d82098dcb4250020693252e41f622","tests/audio/test_omnivoice_avx2_contract.py":"9f4803a58cb5dd79e5182c72cc4ac393a7378507","tests/audio/test_omnivoice_avx2_handoff.py":"cd8c9270f8c3c200f30cb5c8800937819f6f7dd5","tests/audio/test_omnivoice_avx2_legacy_compatibility.py":"9851179e83993aa5cb52f08d8635d6cbdf321546","tests/audio/test_omnivoice_cpu_runtime.py":"ef3c65dbe812be7bfbd1ed08115866825baf0c64","tests/audio/test_omnivoice_output_signal.py":"983cccda2efaeb84162c919b40b5b72ddeab9880","tests/audio/test_omnivoice_profile_cancel.py":"8c877b8eef5bcda9273e8254b07b6fe53c1189d0","tests/audio/test_omnivoice_runtime_inventory.py":"c3cb66d503046f32dc232aa1f140066fe24c3b90","tests/audio/test_production_integrity.py":"53bfda2b544824d48032c5bd2a9de524a6ac00c9","tests/audio/test_production.py":"4ee3689bae3e665d4f33ef35b68d94af60e4355f","tests/audio/test_res01_copy_enrollment.py":"5fdbcfbcebba1b4c349e90f22df21036876b7986","tests/audio/test_res01_dialog_manifest_authority.py":"db1f5f6517f7542f2bed4dfb692e84ff53cfa4c0","tests/audio/test_res01_omnivoice_final_admission.py":"c3836fbbda7b32074abf171048f2c036e4de8135","tests/audio/test_res02_engine_unavailable_status.py":"9ea7fc8039256b5e81f0f9158711481c4e1affbe","tests/audio/test_res03_master_playback_preflight.py":"c144f3020ec853af15ffb1512fe0af7ce0e61d55","tests/audio/test_res03_speech_boundaries.py":"1fe11e89f3beb70966920af809cf49d9e59e6390","tests/audio/test_res04_output_inventory.py":"ea828c9738f1c2299bc940a1f889f728e7cf10d1","tests/audio/test_res05_encoded_production.py":"b22021877e7c5410b50e2f7429d2758e9a30b483","tests/audio/test_res12_audio_snapshot_reads.py":"b7fcbe8ff1891c8adb463414ea44c152e5f7bd7d","tests/audio/test_voice_profile_exchange.py":"33ff32e5d9eae835dedddf6295efa34ed7245997","tests/audio/test_voice_profiles.py":"162e0604ede78bd5bf544db97da58b47c08c2c30","tests/packaging/test_installer_launcher_streams.py":"05e82095598a827281839c390c4c3916d3d1715c","tests/packaging/test_prepare_omnivoice_avx2_toolkit.py":"c722fa5e478320672ae6272b90715a4d14c07aaa","tests/reader/test_live_playback_controls.py":"01c16bdb9cd9fa21fbe23e7a2caffd05661ac4b0","tests/reader/test_live_speech.py":"d5a4b6b0791dab1f68f71bb5a4934b4abfdac704","tests/reader/test_omnivoice_avx2_lease_routing.py":"80c8b5b2da39bddad908acdfe21992c4745bb546","tests/reader/test_res02_live_source_boundaries.py":"dd793e5d1b2c224c16ac9b2e76929da37c25979f","tests/reader/test_res02_live_transport.py":"38a54e4d393a6ac6bc22aed9748833c7c343ef28","tests/reader/test_res02_long_language_route.py":"d29538d49684bf670ff2104e829b6872b1b0926c","tests/reader/test_res02_native_newlines.py":"a512fd042b3c7c1083719ed6572bb40cc4596635","tests/reader/test_res02_speech_commit_guard.py":"c4c74c92227edad089dda86b81550aa8e0159d74","tests/reader/test_utterance_boundaries.py":"fdb02e33a7c6693c4745565d190aab91954550a6","tests/storage/test_voice_profile_backup.py":"ee89861cc24ea33fe82bafcc9b59790f4ca2c587","tests/ui/test_api_connections_locale.py":"f74d4f0edb6b582f2129a0ae3c5b07778878f554","tests/ui/test_api_connections.py":"0b0872fd5871c0a671be2a8652d880ac3c5d6325","tests/ui/test_audio_studio.py":"bea3fcf3820c2965638432f7ae2e07af03a578d0","tests/ui/test_engine_settings.py":"04beb7660477fdb91793753e0d6a2c58cbadd78a","tests/ui/test_managed_voice_profiles.py":"142d0d66c15f77d8e7651ad9541861b41890bace","tests/ui/test_omnivoice_toolkit_setup.py":"6a96fdf23fc04f9d2dbe954d2658966c89faad6a","tests/ui/test_res13_engine_locale.py":"0aae9c619f6480392db3c9acd40ab5b695fe4a66","tests/ui/test_res13_engine_projection.py":"198ace23e7f0578926ba4491a28d0fa524af5f02","tests/ui/test_res13_studio_action_locale.py":"f4cbd21b954769da471830d9186254c4ef5967f4","tests/ui/test_studio_control_language.py":"75d8462027d5a35b6efdc2909a9d1fa74e67fbe0","tests/packaging/test_local_model_setup.py":"5166b1e93de16e962cb06fc63d362f5fa33dc522","tests/test_transcription_diarization.py":"ec73dc557fab3e43a107d0e6d0b5f80447988cf4","tests/e2e/test_res06_local_llm_wait.py":"43be96c8e71d16bde7becfad1f57418742352f16","tests/e2e/test_provider_transport_boundaries.py":"e3d25f498f1314bbea0a16dc4d0c501d6e23fbf0","tests/assistant/test_res06_prompt_studio_contract.py":"5204ca9e8f68f66307df7320ef4d7a2e3d318661","tests/assistant/test_local_llm.py":"6df217bd1df49f73f5270368ebef341efece25fe","tests/assistant/test_planning_handlers.py":"a14ce57eaf5ec23ce5354934d5ba5130775d418a","tests/assistant/test_res06_proposal_review_source.py":"2bbe0f3e55d2c1b7bc3c5ab3356c21c2fb5c89cd","tests/assistant/test_res06_final_review_admission.py":"e485421da80fb5229b758371add51a676a4b5268","tests/assistant/test_res06_proposal_authority.py":"4d052635140cd3d6ab82ece4dbad5567a8be7b5e","tests/assistant/test_res09_local_header_budget.py":"6cf52c02cff4ea6e6dbb25afdbbe4e4b49cdad77","tests/audio/test_res01_named_openvoice_output_authority.py":"d7aeba10fbb057740e2ecb86e9417e4280e53c03","tests/ui/test_res12_save_revision.py":"550f459c52db6d2c7ca57c8a5a2fe1d78f727ec8","tests/audio/test_res04_consolidation_receipt_bounds.py":"0fe24637bbc164ebf6c6819fa9523f02eb3658b0","tests/packaging/test_ci_check_spawn_origins.py":"e45c328a343fc69731d13b7db96f91357ad1e87a"}')
KNOWN_COUNTS = json.loads('{"tests/ui/test_api_connections.py":5,"tests/ui/test_api_connections_locale.py":18,"tests/packaging/test_installer_launcher_streams.py":5,"tests/audio/test_dordiai_native_child.py":36,"tests/audio/test_local_setup_runtime.py":40,"tests/packaging/test_prepare_omnivoice_avx2_toolkit.py":49,"tests/audio/test_omnivoice_avx2_contract.py":70,"tests/audio/test_omnivoice_avx2_admission.py":51,"tests/audio/test_omnivoice_avx2_handoff.py":22,"tests/ui/test_omnivoice_toolkit_setup.py":18,"tests/audio/test_res01_dialog_manifest_authority.py":135,"tests/audio/test_omnivoice_avx2_legacy_compatibility.py":11,"tests/reader/test_omnivoice_avx2_lease_routing.py":6,"tests/audio/test_clip_crossfade.py":56,"tests/audio/test_omnivoice_output_signal.py":91,"tests/audio/test_res01_copy_enrollment.py":17,"tests/audio/test_res01_omnivoice_final_admission.py":31,"tests/audio/test_res03_master_playback_preflight.py":742,"tests/audio/test_res04_output_inventory.py":51,"tests/audio/test_res12_audio_snapshot_reads.py":18,"tests/assistant/test_res06_render_stop_contract.py":8,"tests/packaging/test_local_model_setup.py":35,"tests/test_transcription_diarization.py":94,"tests/e2e/test_res06_local_llm_wait.py":28,"tests/e2e/test_provider_transport_boundaries.py":12,"tests/assistant/test_res06_prompt_studio_contract.py":222,"tests/assistant/test_local_llm.py":124,"tests/assistant/test_planning_handlers.py":42,"tests/assistant/test_res06_proposal_review_source.py":33,"tests/assistant/test_res06_final_review_admission.py":7,"tests/assistant/test_res06_proposal_authority.py":19,"tests/assistant/test_res09_local_header_budget.py":24,"tests/audio/test_res01_named_openvoice_output_authority.py":61,"tests/ui/test_res12_save_revision.py":45,"tests/audio/test_res04_consolidation_receipt_bounds.py":33,"tests/packaging/test_ci_check_spawn_origins.py":3}')
SEVEN_MODULES = tuple(json.loads(r'''["tests/audio/test_clip_crossfade.py","tests/audio/test_omnivoice_output_signal.py","tests/audio/test_res01_copy_enrollment.py","tests/audio/test_res01_omnivoice_final_admission.py","tests/audio/test_res03_master_playback_preflight.py","tests/audio/test_res04_output_inventory.py","tests/audio/test_res12_audio_snapshot_reads.py"]'''))
EXPECTED_SKIPS = json.loads(r'''{"tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[fifo-json]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[fifo-payload]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[fifo-snapshot]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[symlink-json]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[symlink-payload]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[symlink-snapshot]":"POSIX FIFO/symlink race"}''')
RETAINED_AUDIO_NODE_SHA256 = '334ce5196a4a63c14fa190b88d6e9eb67298ee1dcf679902c7f727b136862667'
LOOPBACK_MODULES = frozenset(('tests/assistant/test_res06_real_studio_production.py',
                              'tests/packaging/test_local_model_setup.py',
                              'tests/assistant/test_res06_proposal_authority.py'))
FINAL_REGRESSION_MODULES = ('tests/audio/test_res01_named_openvoice_output_authority.py', 'tests/ui/test_res12_save_revision.py', 'tests/audio/test_res04_consolidation_receipt_bounds.py', 'tests/packaging/test_ci_check_spawn_origins.py')
FINAL_REGRESSION_NODE_SHA256 = '24848f3176ea4a5c79f9f3c0550552c74eea2ebe03a9136c76d83a45198c0ef3'
MAX_XML = 8 * 1024 * 1024
MAX_REPORT = 8 * 1024 * 1024
WORKERS = 2
SELF_PATH = '.github/scripts/run_canonical_focused_cohort.py'

EVIDENCE_DIRECTORY = 'owner-install-results'
EXPECTED_PRODUCTION_FILES = 566
EXPECTED_PRODUCTION_PYTHON_FILES = 491
EXPECTED_INSTALLED_PYTHON_FILES = 489
EXPECTED_COHORT_CASES = 3566


CASE_RETENTION = json.loads('{"current_cases":3441,"current_sha256":"dcf4a50bca9041d33a977059148d1b48e0489837617524cf26dd6d0c3bc80fc3","predecessor_sha256":"1bca58091ae35a76bc5880345dd09a7044450771e326b2fd69b6ae99af231549","original_sha256":"97489779e1685dabd599dc5cb7497c157fc302ff81bc526b43d92881054842a4","added_since_predecessor":["tests/audio/test_production.py::ProductionRenderTests::test_asset_change_after_output_snapshot_verification_is_rejected","tests/audio/test_production.py::ProductionRenderTests::test_late_asset_change_does_not_publish_and_retry_reuses_speech","tests/audio/test_production.py::ProductionRenderTests::test_late_asset_change_during_replay_preserves_old_completion","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_content_binding_reaches_the_last_pcm_block[0.5]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_content_binding_reaches_the_last_pcm_block[1]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_initial_content_digest_preserves_speech_stop[raised-0.5]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_initial_content_digest_preserves_speech_stop[raised-1]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_initial_content_digest_preserves_speech_stop[requested-0.5]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_initial_content_digest_preserves_speech_stop[requested-1]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_preserves_primary_stop_when_native_time_coincides[after-reader-close-0.5]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_preserves_primary_stop_when_native_time_coincides[after-reader-close-1]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_preserves_primary_stop_when_native_time_coincides[post-flush-0.5]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_preserves_primary_stop_when_native_time_coincides[post-flush-1]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_preserves_primary_stop_when_native_time_coincides[publisher-admission-0.5]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_preserves_primary_stop_when_native_time_coincides[publisher-admission-1]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_rejects_changed_pcm_when_native_time_coincides[after-reader-close-0.5]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_rejects_changed_pcm_when_native_time_coincides[after-reader-close-1]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_rejects_changed_pcm_when_native_time_coincides[post-flush-0.5]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_rejects_changed_pcm_when_native_time_coincides[post-flush-1]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_rejects_changed_pcm_when_native_time_coincides[publisher-admission-0.5]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_rejects_changed_pcm_when_native_time_coincides[publisher-admission-1]"],"predecessor_added_since_L":["tests/audio/test_res01_named_openvoice_output_authority.py::test_named_equal_change_time_mutation[after-reader-close-0.5-False]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_equal_change_time_mutation[after-reader-close-0.5-True]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_equal_change_time_mutation[after-reader-close-1-False]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_equal_change_time_mutation[after-reader-close-1-True]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_equal_change_time_mutation[post-flush-0.5-False]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_equal_change_time_mutation[post-flush-0.5-True]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_equal_change_time_mutation[post-flush-1-False]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_equal_change_time_mutation[post-flush-1-True]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_equal_change_time_mutation[publisher-admission-0.5-False]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_equal_change_time_mutation[publisher-admission-0.5-True]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_equal_change_time_mutation[publisher-admission-1-False]","tests/audio/test_res01_named_openvoice_output_authority.py::test_named_equal_change_time_mutation[publisher-admission-1-True]"],"original_final_sha256":"16b56342f530b0472ac4c064aea672ec5cc5d6be0e0e458893617cb6ead54b0d","predecessor_final_sha256":"f945416ff31290aab3ae6889d9ecc3e2f40c318cedc27804582976311cf4ae8f","current_audio_cases":1006,"current_audio_sha256":"334ce5196a4a63c14fa190b88d6e9eb67298ee1dcf679902c7f727b136862667"}')


def verify_retained_case_identity(nodes):
    """Require every historical ID as well as the entire current inventory."""
    current = set(nodes)
    assert len(current) == len(nodes) == CASE_RETENTION['current_cases']
    encode = lambda values: json.dumps(sorted(values), ensure_ascii=True, separators=(',', ':')).encode('ascii')
    check = lambda values, expected: hashlib.sha256(encode(values)).hexdigest() == expected
    assert check(current, CASE_RETENTION['current_sha256'])
    new = set(CASE_RETENTION['added_since_predecessor'])
    assert new <= current
    predecessor = current - new
    assert len(predecessor) == 3420 and check(predecessor, CASE_RETENTION['predecessor_sha256'])
    earlier = set(CASE_RETENTION['predecessor_added_since_L'])
    assert earlier <= predecessor
    original = predecessor - earlier
    assert len(original) == 3408 and check(original, CASE_RETENTION['original_sha256'])
    original_final = {n for n in original if n.split('::')[0] in FINAL_REGRESSION_MODULES}
    predecessor_final = {n for n in predecessor if n.split('::')[0] in FINAL_REGRESSION_MODULES}
    assert len(original_final) == 112 and check(original_final, CASE_RETENTION['original_final_sha256'])
    assert len(predecessor_final) == 124 and check(predecessor_final, CASE_RETENTION['predecessor_final_sha256'])
    assert set(EXPECTED_SKIPS) <= original
    return predecessor


CURRENT_CASE_EXTENSION = json.loads('{"previous_owner":"7acd8a97b8ca0a0e3fc51ca42e3be1c02c9eec6e","previous_cases":3441,"previous_sha256":"dcf4a50bca9041d33a977059148d1b48e0489837617524cf26dd6d0c3bc80fc3","current_cases":3566,"current_sha256":"197ec6363bf3a1fd87ec8973af71f0ed434a4722297f9579a3044e26376c98fa","added_nodes":["tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_bounds_final_asset_verification[sample.txt]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_bounds_final_asset_verification[sample.wav]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_passes_original_parent_identity_to_publication","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rechecks_after_publication_observer[extra-1]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rechecks_after_publication_observer[extra-2]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rechecks_after_publication_observer[hardlink-1]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rechecks_after_publication_observer[hardlink-2]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rechecks_after_publication_observer[manifest.json-1]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rechecks_after_publication_observer[manifest.json-2]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rechecks_after_publication_observer[none-1]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rechecks_after_publication_observer[none-2]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rechecks_after_publication_observer[oversize-1]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rechecks_after_publication_observer[oversize-2]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rechecks_after_publication_observer[sample.txt-1]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rechecks_after_publication_observer[sample.txt-2]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rechecks_after_publication_observer[sample.wav-1]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rechecks_after_publication_observer[sample.wav-2]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rechecks_after_publication_observer[stop-1]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rechecks_after_publication_observer[stop-2]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rejects_external_hardlink[manifest.json]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rejects_external_hardlink[sample.txt]","tests/audio/test_kx47_omnivoice.py::test_private_omnivoice_profile_rejects_external_hardlink[sample.wav]","tests/reader/test_utterance_boundaries.py::test_leading_blank_lines_never_hide_first_readable_unit[\\\\n]","tests/reader/test_utterance_boundaries.py::test_leading_blank_lines_never_hide_first_readable_unit[\\\\r\\\\n]","tests/reader/test_utterance_boundaries.py::test_leading_blank_lines_never_hide_first_readable_unit[\\\\r]","tests/reader/test_utterance_boundaries.py::test_leading_blank_lines_never_hide_first_readable_unit[\\\\u2028]","tests/reader/test_utterance_boundaries.py::test_leading_blank_lines_never_hide_first_readable_unit[\\\\u2029]","tests/reader/test_utterance_boundaries.py::test_leading_blank_lines_never_hide_first_readable_unit[\\\\x0b]","tests/reader/test_utterance_boundaries.py::test_leading_blank_lines_never_hide_first_readable_unit[\\\\x0c]","tests/reader/test_utterance_boundaries.py::test_leading_blank_lines_never_hide_first_readable_unit[\\\\x1c]","tests/reader/test_utterance_boundaries.py::test_leading_blank_lines_never_hide_first_readable_unit[\\\\x1d]","tests/reader/test_utterance_boundaries.py::test_leading_blank_lines_never_hide_first_readable_unit[\\\\x1e]","tests/reader/test_utterance_boundaries.py::test_leading_blank_lines_never_hide_first_readable_unit[\\\\x85]","tests/reader/test_utterance_boundaries.py::test_live_utterance_does_not_mix_adjacent_source_lines[\\\\n]","tests/reader/test_utterance_boundaries.py::test_live_utterance_does_not_mix_adjacent_source_lines[\\\\r\\\\n]","tests/reader/test_utterance_boundaries.py::test_live_utterance_does_not_mix_adjacent_source_lines[\\\\r]","tests/reader/test_utterance_boundaries.py::test_live_utterance_does_not_mix_adjacent_source_lines[\\\\u2028]","tests/reader/test_utterance_boundaries.py::test_live_utterance_does_not_mix_adjacent_source_lines[\\\\u2029]","tests/reader/test_utterance_boundaries.py::test_live_utterance_does_not_mix_adjacent_source_lines[\\\\x0b]","tests/reader/test_utterance_boundaries.py::test_live_utterance_does_not_mix_adjacent_source_lines[\\\\x0c]","tests/reader/test_utterance_boundaries.py::test_live_utterance_does_not_mix_adjacent_source_lines[\\\\x1c]","tests/reader/test_utterance_boundaries.py::test_live_utterance_does_not_mix_adjacent_source_lines[\\\\x1d]","tests/reader/test_utterance_boundaries.py::test_live_utterance_does_not_mix_adjacent_source_lines[\\\\x1e]","tests/reader/test_utterance_boundaries.py::test_live_utterance_does_not_mix_adjacent_source_lines[\\\\x85]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[line-\\\\n]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[line-\\\\r\\\\n]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[line-\\\\r]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[line-\\\\u2028]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[line-\\\\u2029]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[line-\\\\x0b]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[line-\\\\x0c]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[line-\\\\x1c]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[line-\\\\x1d]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[line-\\\\x1e]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[line-\\\\x85]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[sentence-\\\\n]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[sentence-\\\\r\\\\n]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[sentence-\\\\r]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[sentence-\\\\u2028]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[sentence-\\\\u2029]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[sentence-\\\\x0b]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[sentence-\\\\x0c]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[sentence-\\\\x1c]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[sentence-\\\\x1d]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[sentence-\\\\x1e]","tests/reader/test_utterance_boundaries.py::test_navigation_keeps_every_source_line[sentence-\\\\x85]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[-\\\\n]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[-\\\\r\\\\n]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[-\\\\r]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[-\\\\u2028]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[-\\\\u2029]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[-\\\\x0b]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[-\\\\x0c]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[-\\\\x1c]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[-\\\\x1d]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[-\\\\x1e]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[-\\\\x85]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\t -\\\\n]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\t -\\\\r\\\\n]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\t -\\\\r]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\t -\\\\u2028]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\t -\\\\u2029]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\t -\\\\x0b]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\t -\\\\x0c]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\t -\\\\x1c]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\t -\\\\x1d]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\t -\\\\x1e]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\t -\\\\x85]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\u2003\\\\u202f-\\\\n]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\u2003\\\\u202f-\\\\r\\\\n]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\u2003\\\\u202f-\\\\r]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\u2003\\\\u202f-\\\\u2028]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\u2003\\\\u202f-\\\\u2029]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\u2003\\\\u202f-\\\\x0b]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\u2003\\\\u202f-\\\\x0c]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\u2003\\\\u202f-\\\\x1c]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\u2003\\\\u202f-\\\\x1d]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\u2003\\\\u202f-\\\\x1e]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\u2003\\\\u202f-\\\\x85]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\xa0-\\\\n]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\xa0-\\\\r\\\\n]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\xa0-\\\\r]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\xa0-\\\\u2028]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\xa0-\\\\u2029]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\xa0-\\\\x0b]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\xa0-\\\\x0c]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\xa0-\\\\x1c]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\xa0-\\\\x1d]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\xa0-\\\\x1e]","tests/reader/test_utterance_boundaries.py::test_paragraph_keeps_exact_blank_line_separator[\\\\xa0-\\\\x85]","tests/reader/test_utterance_boundaries.py::test_single_linebreak_stays_in_paragraph[\\\\n]","tests/reader/test_utterance_boundaries.py::test_single_linebreak_stays_in_paragraph[\\\\r\\\\n]","tests/reader/test_utterance_boundaries.py::test_single_linebreak_stays_in_paragraph[\\\\r]","tests/reader/test_utterance_boundaries.py::test_single_linebreak_stays_in_paragraph[\\\\u2028]","tests/reader/test_utterance_boundaries.py::test_single_linebreak_stays_in_paragraph[\\\\x0b]","tests/reader/test_utterance_boundaries.py::test_single_linebreak_stays_in_paragraph[\\\\x0c]","tests/reader/test_utterance_boundaries.py::test_single_linebreak_stays_in_paragraph[\\\\x1c]","tests/reader/test_utterance_boundaries.py::test_single_linebreak_stays_in_paragraph[\\\\x1d]","tests/reader/test_utterance_boundaries.py::test_single_linebreak_stays_in_paragraph[\\\\x1e]","tests/reader/test_utterance_boundaries.py::test_single_linebreak_stays_in_paragraph[\\\\x85]","tests/reader/test_utterance_boundaries.py::test_source_line_break_after_size_cap_resets_full_session_language_route[\\\\x0b]","tests/reader/test_utterance_boundaries.py::test_source_line_break_after_size_cap_resets_full_session_language_route[\\\\x0c]","tests/reader/test_utterance_boundaries.py::test_source_line_break_after_size_cap_resets_full_session_language_route[\\\\x1c]","tests/reader/test_utterance_boundaries.py::test_source_line_break_after_size_cap_resets_full_session_language_route[\\\\x1d]","tests/reader/test_utterance_boundaries.py::test_source_line_break_after_size_cap_resets_full_session_language_route[\\\\x1e]"]}')


def verify_current_case_identity(nodes):
    # Require exact additions and independently retain the complete 7acd cohort.
    current = set(nodes)
    extension = CURRENT_CASE_EXTENSION
    encode = lambda values: json.dumps(sorted(values), ensure_ascii=True, separators=(',', ':')).encode('ascii')
    check = lambda values, expected: hashlib.sha256(encode(values)).hexdigest() == expected
    assert len(current) == len(nodes) == EXPECTED_COHORT_CASES == extension['current_cases']
    assert check(current, extension['current_sha256'])
    added = set(extension['added_nodes'])
    assert len(added) == len(extension['added_nodes']) and added <= current
    retained = current - added
    assert len(retained) == extension['previous_cases'] == CASE_RETENTION['current_cases'] == 3441
    assert extension['previous_sha256'] == CASE_RETENTION['current_sha256']
    assert check(retained, extension['previous_sha256'])
    return verify_retained_case_identity(sorted(retained))


SOURCE_ONLY_CONTRACTS = json.loads('[{"path":".github/scripts/test_windows_nvda_audio_sessions.py","cwd":".","module":".github/scripts/test_windows_nvda_audio_sessions.py","cases":33,"kind":"PORTABLE_AUDIO_SESSION_DIAGNOSTIC_SOURCE_CONTRACTS","blob":"1ee0f0c222c937c3ca1962894f84e4d82c93aae9","nodes":[".github/scripts/test_windows_nvda_audio_sessions.py::CommandLineContracts::test_cli_does_not_call_attempted_native_work_not_run_when_first_observation_fails",".github/scripts/test_windows_nvda_audio_sessions.py::CommandLineContracts::test_cli_retains_completed_snapshots_and_attempted_status_on_later_native_failure",".github/scripts/test_windows_nvda_audio_sessions.py::CommandLineContracts::test_existing_output_is_never_overwritten",".github/scripts/test_windows_nvda_audio_sessions.py::CommandLineContracts::test_stop_sentinel_is_absent_initially_and_only_an_empty_regular_file_stops",".github/scripts/test_windows_nvda_audio_sessions.py::CommandLineContracts::test_stop_sentinel_refuses_symlink_and_directory_metadata",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_absent_default_is_observed_without_fallback_or_new_endpoint",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_channel_values_and_native_session_states_are_validated",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_cleanup_only_failure_inside_caller_except_remains_a_failure",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_cross_process_creator_pid_is_ambiguous_never_exact_target",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_deadline_after_native_acquisition_cannot_skip_release",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_endpoint_session_target_and_channel_cardinality_caps_release_everything",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_exact_native_getters_report_owned_pid_without_changing_routing",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_failed_call_with_owned_output_still_releases_its_reference",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_invalid_target_pid_is_rejected_before_com_initialization",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_malformed_allocated_native_string_is_freed_on_decode_error",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_native_scalar_values_must_be_finite_and_in_the_documented_range",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_negative_native_session_count_is_rejected_before_indexing",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_optional_unsupported_interfaces_are_explicit_and_never_report_zero",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_pending_native_call_is_not_returned_as_a_complete_snapshot",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_primary_native_failure_retains_cleanup_error_without_masking_it",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_public_snapshot_keeps_acquisition_and_release_on_one_fresh_mta_worker",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_public_worker_preserves_the_original_cleanup_baseexception",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_real_native_failure_is_not_relabelled_optional_unavailable",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_same_pid_sessions_on_multiple_endpoints_are_retained_without_selection",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_successful_existing_apartment_is_balanced_but_failed_initialization_is_not",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_unknown_success_or_failed_process_identity_never_qualifies_target",".github/scripts/test_windows_nvda_audio_sessions.py::SamplingContracts::test_existing_owner_stop_performs_no_native_observation",".github/scripts/test_windows_nvda_audio_sessions.py::SamplingContracts::test_invalid_finite_bounds_reject_before_observation",".github/scripts/test_windows_nvda_audio_sessions.py::SamplingContracts::test_observer_baseexception_is_preserved_and_no_second_sample_is_attempted",".github/scripts/test_windows_nvda_audio_sessions.py::SamplingContracts::test_output_budget_is_enforced_before_another_sample",".github/scripts/test_windows_nvda_audio_sessions.py::SamplingContracts::test_owner_stop_stops_after_the_current_complete_observation",".github/scripts/test_windows_nvda_audio_sessions.py::SamplingContracts::test_sample_cap_is_independent_of_clock_progress",".github/scripts/test_windows_nvda_audio_sessions.py::SamplingContracts::test_time_bound_stops_fresh_observations"],"nodes_sha256":"9fd13cddedf22c7f12ee373c43475fd6b4012342e043b3a38aa8f21751e65276","repository_nodes":[".github/scripts/test_windows_nvda_audio_sessions.py::CommandLineContracts::test_cli_does_not_call_attempted_native_work_not_run_when_first_observation_fails",".github/scripts/test_windows_nvda_audio_sessions.py::CommandLineContracts::test_cli_retains_completed_snapshots_and_attempted_status_on_later_native_failure",".github/scripts/test_windows_nvda_audio_sessions.py::CommandLineContracts::test_existing_output_is_never_overwritten",".github/scripts/test_windows_nvda_audio_sessions.py::CommandLineContracts::test_stop_sentinel_is_absent_initially_and_only_an_empty_regular_file_stops",".github/scripts/test_windows_nvda_audio_sessions.py::CommandLineContracts::test_stop_sentinel_refuses_symlink_and_directory_metadata",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_absent_default_is_observed_without_fallback_or_new_endpoint",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_channel_values_and_native_session_states_are_validated",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_cleanup_only_failure_inside_caller_except_remains_a_failure",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_cross_process_creator_pid_is_ambiguous_never_exact_target",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_deadline_after_native_acquisition_cannot_skip_release",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_endpoint_session_target_and_channel_cardinality_caps_release_everything",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_exact_native_getters_report_owned_pid_without_changing_routing",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_failed_call_with_owned_output_still_releases_its_reference",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_invalid_target_pid_is_rejected_before_com_initialization",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_malformed_allocated_native_string_is_freed_on_decode_error",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_native_scalar_values_must_be_finite_and_in_the_documented_range",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_negative_native_session_count_is_rejected_before_indexing",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_optional_unsupported_interfaces_are_explicit_and_never_report_zero",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_pending_native_call_is_not_returned_as_a_complete_snapshot",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_primary_native_failure_retains_cleanup_error_without_masking_it",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_public_snapshot_keeps_acquisition_and_release_on_one_fresh_mta_worker",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_public_worker_preserves_the_original_cleanup_baseexception",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_real_native_failure_is_not_relabelled_optional_unavailable",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_same_pid_sessions_on_multiple_endpoints_are_retained_without_selection",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_successful_existing_apartment_is_balanced_but_failed_initialization_is_not",".github/scripts/test_windows_nvda_audio_sessions.py::NativeSessionContracts::test_unknown_success_or_failed_process_identity_never_qualifies_target",".github/scripts/test_windows_nvda_audio_sessions.py::SamplingContracts::test_existing_owner_stop_performs_no_native_observation",".github/scripts/test_windows_nvda_audio_sessions.py::SamplingContracts::test_invalid_finite_bounds_reject_before_observation",".github/scripts/test_windows_nvda_audio_sessions.py::SamplingContracts::test_observer_baseexception_is_preserved_and_no_second_sample_is_attempted",".github/scripts/test_windows_nvda_audio_sessions.py::SamplingContracts::test_output_budget_is_enforced_before_another_sample",".github/scripts/test_windows_nvda_audio_sessions.py::SamplingContracts::test_owner_stop_stops_after_the_current_complete_observation",".github/scripts/test_windows_nvda_audio_sessions.py::SamplingContracts::test_sample_cap_is_independent_of_clock_progress",".github/scripts/test_windows_nvda_audio_sessions.py::SamplingContracts::test_time_bound_stops_fresh_observations"],"repository_nodes_sha256":"9fd13cddedf22c7f12ee373c43475fd6b4012342e043b3a38aa8f21751e65276"}]')
SOURCE_ONLY_INPUT_BLOBS = json.loads('{".github/scripts/test_windows_nvda_audio_sessions.py":"1ee0f0c222c937c3ca1962894f84e4d82c93aae9",".github/scripts/windows_nvda_audio_sessions.py":"d456ce069bfab51f27b05ae2b067bd05e7e832fd"}')


def verify_source_only_result(spec, observed, exit_code):
    """Require every collected diagnostic case and every clean pytest phase."""
    nodes = observed['nodes']
    assert nodes == sorted(set(nodes)) == spec['nodes']
    assert len(nodes) == spec['cases']
    assert all(node.split('::')[0] == spec['module'] for node in nodes)
    encoded = json.dumps(nodes, ensure_ascii=True, separators=(',', ':')).encode('ascii')
    assert hashlib.sha256(encoded).hexdigest() == spec['nodes_sha256']
    assert exit_code == 0 and observed['unexpected_outcome'] is False
    expected = sorted([node, phase, 1] for node in nodes for phase in ('setup', 'call', 'teardown'))
    assert observed['completed_phases'] == expected
    repository_nodes = [spec['path'] + '::' + node.split('::', 1)[1] for node in nodes]
    assert repository_nodes == spec['repository_nodes']
    encoded = json.dumps(repository_nodes, ensure_ascii=True, separators=(',', ':')).encode('ascii')
    assert hashlib.sha256(encoded).hexdigest() == spec['repository_nodes_sha256']
    return repository_nodes


def source_diagnostics_main():
    """Execute only the explicitly bound portable/source probes, never installed acceptance."""
    parser = argparse.ArgumentParser()
    parser.add_argument('--source-diagnostics', action='store_true', required=True)
    parser.add_argument('--project', type=Path, required=True)
    args = parser.parse_args()
    project = args.project.resolve(strict=True)
    root = project.parent
    before = source_binding(project)
    assert SOURCE_ONLY_CONTRACTS == before['source_only_contracts']
    assert SOURCE_ONLY_INPUT_BLOBS == before['source_only_input_blobs']
    assert [(row['path'], row['cases']) for row in SOURCE_ONLY_CONTRACTS] == [
        ('.github/scripts/test_windows_nvda_audio_sessions.py', 33)]
    for path, expected in SOURCE_ONLY_INPUT_BLOBS.items():
        assert blob(held_read(root / path, 2 * 1024 * 1024)) == expected, path
    driver = load_driver(project)
    output = project / EVIDENCE_DIRECTORY / 'source-only-diagnostic-contracts'
    output.mkdir()
    report = {'schema': 'resonance.source-only-diagnostic-contracts/1', 'status': 'FAIL',
        'producer_commit': before['producer_commit'], 'source_commit': PRODUCT,
        'source_tree': PRODUCT_TREE, 'scope': 'SOURCE_ONLY_DIAGNOSTIC_CONTRACTS',
        'installed_acceptance': 'NOT_RUN', 'native_acceptance': 'NOT_RUN',
        'module_timeout_seconds': 600, 'module_log_limit_bytes': 16 * 1024 * 1024,
        'records': []}
    primary = None
    try:
        environment = dict(os.environ)
        for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH', 'CARR_CI_ALLOW_LOOPBACK'):
            environment.pop(key, None)
        environment.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', PYTHONDONTWRITEBYTECODE='1',
            ORT_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_TELEMETRY='1',
            HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')
        for index, spec in enumerate(SOURCE_ONLY_CONTRACTS):
            path = root / spec['path']
            assert blob(held_read(path, 2 * 1024 * 1024)) == spec['blob'], spec['path']
            cwd = (root / spec['cwd']).resolve(strict=True)
            assert (cwd / spec['module']).resolve(strict=True) == path.resolve(strict=True)
            row = {'path': spec['path'], 'kind': spec['kind'], 'status': 'FAIL',
                   'module_blob': spec['blob'], 'scope': 'SOURCE_ONLY', 'errors': []}
            report['records'].append(row)
            try:
                with driver._report_directory(spec['path']) as temporary:
                    result_path = Path(temporary) / 'source-only-result.json'
                    junit = Path(temporary) / 'junit.xml'
                    # Execute the entire original child unchanged. Its strict policy
                    # decides exit status; finally retains its actual selected/phase data.
                    child = ('import json\nfrom pathlib import Path\n'
                        + 'scope = {"REQUIRE_ALL_COLLECTED": True}\n'
                        + 'try:\n    exec(' + repr(driver.PYTEST_CHILD) + ', scope)\n'
                        + 'finally:\n'
                        + '    policy = scope.get("policy")\n'
                        + '    record = {"nodes": sorted(policy.selected.elements()) if policy else [], '
                        + '"unexpected_outcome": policy.seen if policy else True, '
                        + '"completed_phases": sorted([node, phase, count] for (node, phase), count '
                        + 'in policy.completed.items()) if policy else []}\n'
                        + '    with Path(' + repr(str(result_path)) + ').open("x", encoding="utf-8") as stream:\n'
                        + '        json.dump(record, stream, sort_keys=True)\n')
                    command = [sys.executable, '-I', '-B', '-X', 'utf8', '-c', child,
                        'offline', 'source', str(project), '--import-mode=importlib', '--rootdir=.',
                        '-p', 'no:cacheprovider', '-o', 'addopts=', '-o', 'xfail_strict=true',
                        '-o', 'faulthandler_timeout=120', '-vv', '--durations=5',
                        '--junitxml', str(junit), '--basetemp', str(Path(temporary) / 'pytest'),
                        '--', spec['module']]
                    code = driver._run_test_process(command, env=environment, cwd=cwd)
                    raw = held_read(result_path, MAX_REPORT)
                    observed = json.loads(raw)
                    write_new(output / f'{index:02d}-result.json', raw, MAX_REPORT)
                    xml = held_read(junit, MAX_XML)
                    write_new(output / f'{index:02d}.xml', xml, MAX_XML)
                    row.update(pytest_exit=code, selected=len(observed['nodes']),
                        result_sha256=hashlib.sha256(raw).hexdigest(),
                        junit_sha256=hashlib.sha256(xml).hexdigest())
                    row['repository_nodes'] = verify_source_only_result(spec, observed, code)
                    row['repository_nodes_sha256'] = spec['repository_nodes_sha256']
                # The original owned family and private report directory have settled.
                row['status'] = 'PASS'
            except BaseException as error:
                row['errors'].append({'type': type(error).__name__, 'message': str(error)})
                raise
            finally:
                write_new(output / f'{index:02d}.json', json_bytes(row), MAX_REPORT)
        after = source_binding(project)
        assert after == before
        for path, expected in SOURCE_ONLY_INPUT_BLOBS.items():
            assert blob(held_read(root / path, 2 * 1024 * 1024)) == expected, path
        assert len(report['records']) == 1 and all(row['status'] == 'PASS' for row in report['records'])
        report['cases'] = sum(row['selected'] for row in report['records'])
        assert report['cases'] == 33
        report['status'] = 'PASS'
    except BaseException as error:
        primary = error
        report['error'] = {'type': type(error).__name__, 'message': str(error)}
        traceback.print_exc()
    finally:
        try:
            write_new(project / EVIDENCE_DIRECTORY / 'source-only-diagnostic-contracts.json',
                      json_bytes(report), MAX_REPORT)
            print(json.dumps({key: value for key, value in report.items() if key != 'records'},
                             sort_keys=True), flush=True)
        except BaseException as retention_error:
            if primary is None:
                raise
            primary.add_note('Source-only receipt retention also failed: ' + type(retention_error).__name__)
    if primary is not None:
        raise primary
    return 0


def blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_mode, info.st_nlink)


def path_matches_descriptor(path, path_info, descriptor_info):
    expected = list(stamp(descriptor_info))
    # CPython 3.11 win32_xstat_impl adds these suffix-derived bits to path stat.
    # _Py_fstat_noraise reports the descriptor mode without that path annotation.
    if os.name == 'nt' and path.suffix.lower() in ('.exe', '.bat', '.cmd', '.com'):
        expected[5] |= 0o111
    return stamp(path_info) == tuple(expected)


def held_read(path, limit):
    initial = path.lstat()
    assert stat.S_ISREG(initial.st_mode) and initial.st_nlink == 1, str(path)
    assert not getattr(initial, 'st_file_attributes', 0) & 0x400
    assert 0 <= initial.st_size <= limit
    with path.open('rb', buffering=0) as stream:
        opened = os.fstat(stream.fileno())
        assert path_matches_descriptor(path, initial, opened)
        raw = stream.read(limit + 1)
        assert len(raw) == initial.st_size
        stream.seek(0)
        assert stream.read(limit + 1) == raw
        assert stamp(opened) == stamp(os.fstat(stream.fileno()))
        assert stamp(initial) == stamp(path.lstat())
    return raw


def write_new(path, raw, limit):
    assert len(raw) <= limit
    with path.open('xb', buffering=0) as stream:
        assert stream.write(raw) == len(raw)
        stream.flush()
        os.fsync(stream.fileno())
    assert held_read(path, limit) == raw


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True) + '\n').encode('ascii')


def source_binding(project):
    assert re.fullmatch('[0-9a-f]{40}', PRODUCT) and re.fullmatch('[0-9a-f]{40}', PRODUCT_TREE)
    raw = held_read(project / EVIDENCE_DIRECTORY / 'focused-source-binding.json', 2 * 1024 * 1024)
    bound = json.loads(raw)
    assert bound['status'] == 'SOURCE_BOUND'
    assert bound['producer_commit'] == os.environ['GITHUB_SHA']
    assert bound['composed_parent'] == PRODUCT and bound['composed_tree'] == PRODUCT_TREE
    assert bound['production_count'] == EXPECTED_PRODUCTION_FILES
    assert bound['production_python_count'] == EXPECTED_PRODUCTION_PYTHON_FILES
    assert len(bound['production_files']) == EXPECTED_PRODUCTION_FILES and len(MODULES) == 69
    assert len(KNOWN_COUNTS) == 36 and len(SEVEN_MODULES) == 7 and len(EXPECTED_SKIPS) == 6
    assert len(FINAL_REGRESSION_MODULES) == 4 and set(FINAL_REGRESSION_MODULES) <= set(MODULES)
    root = project.parent
    for relative, row in bound['production_files'].items():
        data = held_read(root / relative, 2 * 1024 * 1024)
        assert len(data) == row['bytes'] and hashlib.sha256(data).hexdigest() == row['sha256'], relative
        assert blob(data) == row['blob'], relative
    for relative, expected in bound['source_pins'].items():
        assert blob(held_read(root / relative, 2 * 1024 * 1024)) == expected, relative
    assert blob(held_read(Path(__file__).resolve(strict=True), 128 * 1024)) == bound['source_pins'][SELF_PATH]
    for relative, expected in MODULES.items():
        assert blob(held_read(project / relative, 2 * 1024 * 1024)) == expected, relative
    for command, expected in ((['rev-parse', 'HEAD'], bound['producer_commit']),
                              (['rev-parse', 'HEAD^{tree}'], bound['producer_tree'])):
        assert subprocess.check_output(['git', *command], cwd=root).decode('ascii').strip() == expected
    assert not subprocess.check_output(['git', 'status', '--porcelain', '--untracked-files=no'], cwd=root).strip()
    return bound


def load_driver(project):
    path = project / 'scripts/ci_check.py'
    assert blob(held_read(path, 64 * 1024)) == DRIVER_BLOB
    spec = importlib.util.spec_from_file_location('_focused_original_ci_check', path)
    driver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(driver)
    assert driver.SUITE_TIMEOUT_SECONDS == 600
    assert driver.PROCESS_LOG_LIMIT_BYTES == 16 * 1024 * 1024
    assert LOOPBACK_MODULES <= driver.LOOPBACK_SUITES
    return driver


def case_node(module, case):
    pieces = case.get('classname', '').split('.')
    stem = Path(module).stem
    assert pieces.count(stem) == 1, (module, pieces)
    index = pieces.index(stem)
    assert pieces[:index + 1] in ([stem], module[:-3].split('/')), (module, pieces)
    suffix = pieces[index + 1:] + [case.get('name', '')]
    assert all(suffix), module
    return module + '::' + '::'.join(suffix)


INSTALLED_PREFIX = r'''
import importlib, json, os, pathlib, sys
_focused_root = pathlib.Path(os.environ['CARR_FOCUSED_INSTALLED_ROOT']).resolve(strict=True)
assert pathlib.Path(sys.executable).resolve(strict=True).is_relative_to(_focused_root / '.venv')
for _focused_name in ('carr_library', 'bootstrap'):
    _focused_package = importlib.import_module(_focused_name)
    assert pathlib.Path(_focused_package.__file__).resolve(strict=True).is_relative_to(_focused_root / '.venv')
from carr_library.native_runtime import activate_bundled_runtime
_focused_native_handle = activate_bundled_runtime(bundle_root=_focused_root)
assert _focused_native_handle is not None
'''


FOCUSED_SNAPSHOT_SKIP_POLICY = r'''
import os
_focused_expected_skips = @EXPECTED_SKIPS@

class FocusedSnapshotPolicy(RejectExpectedFailures):
    def __init__(self):
        super().__init__()
        self.observed_skips = Counter()
        if os.name != 'nt':
            self.seen = True
            print('FAIL: the six focused POSIX skip exceptions are Windows-only', flush=True)

    def pytest_runtest_logreport(self, report):
        reason = _focused_expected_skips.get(report.nodeid)
        representation = report.longrepr
        if (os.name == 'nt' and type(report) is pytest.TestReport
                and report.skipped and not hasattr(report, 'wasxfail')
                and report.when == 'setup' and reason is not None
                and type(representation) is tuple and len(representation) == 3
                and representation[2] == 'Skipped: ' + reason):
            self.observed_skips[report.nodeid] += 1
            if self.observed_skips[report.nodeid] != 1:
                self.seen = True
            return
        super().pytest_runtest_logreport(report)

policy = FocusedSnapshotPolicy()
'''

FOCUSED_SNAPSHOT_REQUIRED_PHASES = '''expected = Counter((nodeid, phase) for nodeid in policy.selected.elements()
                   for phase in (('teardown',) if nodeid in _focused_expected_skips
                                 else ('setup', 'call', 'teardown')))
if policy.observed_skips != Counter(_focused_expected_skips.keys()):
    policy.seen = True
'''


def focused_pytest_child(driver, module):
    expected = {node: reason for node, reason in EXPECTED_SKIPS.items()
                if node.startswith(module + '::')}
    if not expected:
        return driver.PYTEST_CHILD
    assert module == 'tests/audio/test_res12_audio_snapshot_reads.py' and len(expected) == 6
    original_policy = 'policy = RejectExpectedFailures()\n'
    original_phases = ("expected = Counter((nodeid, phase) for nodeid in policy.selected.elements()\n"
                       "                   for phase in ('setup', 'call', 'teardown'))\n")
    assert driver.PYTEST_CHILD.count(original_policy) == driver.PYTEST_CHILD.count(original_phases) == 1
    # Keep skipped setup observations separate from passed phases. Only a real
    # teardown is required after each exact Windows-only setup skip; no call or
    # successful setup phase is invented. Every other module keeps the original
    # strict child byte-for-byte, including failed collection and deselection.
    child = driver.PYTEST_CHILD.replace(original_policy,
        FOCUSED_SNAPSHOT_SKIP_POLICY.replace('@EXPECTED_SKIPS@', repr(expected)).lstrip('\n'))
    return child.replace(original_phases, FOCUSED_SNAPSHOT_REQUIRED_PHASES)


def run_module(index, module, project, output, mode, driver, bundle, audio_runtime):
    started = time.monotonic()
    record = {'module': module, 'blob': MODULES[module], 'status': 'FAIL',
              'pytest_exit': None, 'cases': [], 'errors': []}
    environment = dict(os.environ)
    for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH', 'CARR_CI_ALLOW_LOOPBACK'):
        environment.pop(key, None)
    environment.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', PYTHONDONTWRITEBYTECODE='1',
        ORT_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_TELEMETRY='1',
        HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')
    if mode == 'source':
        environment['PYTHONPATH'] = os.pathsep.join((str(project / 'src'), str(project)))
    else:
        environment['CARR_FOCUSED_INSTALLED_ROOT'] = str(bundle)
    environment['CARR_FFMPEG'] = str(audio_runtime / 'ffmpeg.exe')
    paths = [str(audio_runtime)]
    if bundle is not None:
        paths.append(str(bundle / 'ocr'))
    environment['PATH'] = os.pathsep.join((*paths, environment.get('PATH', '')))
    network = 'numeric-loopback' if module in LOOPBACK_MODULES else 'offline'
    assert network != 'numeric-loopback' or module in driver.LOOPBACK_SUITES
    child = (INSTALLED_PREFIX if mode == 'installed' else '') + 'REQUIRE_ALL_COLLECTED = True\n' + focused_pytest_child(driver, module)
    primary = None
    try:
        with driver._report_directory(module) as temporary:
            report = Path(temporary) / 'junit.xml'
            if mode == 'installed':
                child = ('INSTALLED_SPAWN_MAIN = ' + repr(str(Path(temporary) / 'installed-spawn.py'))
                         + '\n' + child)
            command = [sys.executable, *(['-I', '-B'] if mode == 'installed' else ['-B']),
                '-X', 'utf8', '-c', child, network, mode, str(project),
                *(['-o', 'pythonpath=.', '--import-mode=importlib'] if mode == 'installed' else []),
                '-o', 'addopts=', '-o', 'xfail_strict=true', '-o', 'faulthandler_timeout=120',
                '-vv', '--durations=5', '--junitxml', str(report),
                '--basetemp', str(Path(temporary) / 'pytest'), '--', str(project / module)]
            record['pytest_exit'] = driver._run_test_process(command, env=environment, cwd=project)
            raw = held_read(report, MAX_XML)
            document = ET.fromstring(raw)
            cases = list(document.iter('testcase'))
            assert cases and not any(suite.findall('error') for suite in document.iter('testsuite'))
            for case in cases:
                node = case_node(module, case)
                failure, error, skipped = (case.find(name) for name in ('failure', 'error', 'skipped'))
                assert sum(item is not None for item in (failure, error, skipped)) <= 1
                record['cases'].append({'nodeid': node,
                    'outcome': ('FAILED' if failure is not None else 'ERROR' if error is not None else
                                'SKIPPED' if skipped is not None else 'PASSED'),
                    'skip': None if skipped is None else dict(skipped.attrib)})
            nodes = [row['nodeid'] for row in record['cases']]
            assert len(nodes) == len(set(nodes))
            record['collected'] = len(nodes)
            record['passed'] = sum(row['outcome'] == 'PASSED' for row in record['cases'])
            record['failed'] = sum(row['outcome'] == 'FAILED' for row in record['cases'])
            record['case_errors'] = sum(row['outcome'] == 'ERROR' for row in record['cases'])
            record['skipped'] = sum(row['outcome'] == 'SKIPPED' for row in record['cases'])
            xml_name = f'{index:02d}.xml'
            write_new(output / xml_name, raw, MAX_XML)
            record['junit'] = {'path': xml_name, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
            assert record['pytest_exit'] == 0 and record['failed'] == record['case_errors'] == 0
            if module in KNOWN_COUNTS:
                assert len(nodes) == KNOWN_COUNTS[module], (module, len(nodes))
            expected = {node: reason for node, reason in EXPECTED_SKIPS.items() if node.startswith(module + '::')}
            actual = {row['nodeid']: row['skip'] for row in record['cases'] if row['outcome'] == 'SKIPPED'}
            assert set(actual) == set(expected), module
            assert all(row.get('type') == 'pytest.skip' and row.get('message') == expected[node]
                       for node, row in actual.items()), module
        # Only mark success after the original owned family and report directory have settled.
        record['status'] = 'PASS'
    except Exception as error:
        primary = error
        record['errors'].append({'type': type(error).__name__, 'message': str(error)})
        traceback.print_exc()
    record['elapsed_seconds'] = round(time.monotonic() - started, 3)
    try:
        write_new(output / f'{index:02d}.json', json_bytes(record), MAX_REPORT)
        print(json.dumps({key: value for key, value in record.items() if key != 'cases'}, sort_keys=True), flush=True)
    except BaseException as retention_error:
        if primary is None:
            raise
        primary.add_note('Module receipt retention also failed: ' + type(retention_error).__name__)
        raise primary
    return record


def installed_identity(project, bundle, driver):
    import importlib
    selected = {}
    for name in ('carr_library', 'bootstrap'):
        module = importlib.import_module(name)
        path = Path(module.__file__).resolve(strict=True)
        assert path.is_relative_to(bundle / '.venv')
        selected[name] = path.parent
    namespace = {}
    exec(compile(driver.INSTALLED_IDENTITY, '<original installed identity>', 'exec', dont_inherit=True), namespace)
    checked = namespace['verify_packaged_python'](project, selected)
    assert checked == EXPECTED_INSTALLED_PYTHON_FILES
    return {'python': str(Path(sys.executable).resolve(strict=True)),
            'package_roots': {key: str(path) for key, path in selected.items()},
            'declared_python_files': checked}


def owner_json(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            assert key not in result, key
            result[key] = value
        return result

    def invalid_number(value):
        raise ValueError('Non-finite owner metadata number: ' + value)

    result = json.loads(raw, object_pairs_hook=unique, parse_constant=invalid_number)
    assert type(result) is dict
    return result


def owner_records(assembly, receipt, base, installed, proof, *, base_sha, installed_sha,
                  producer, producer_tree, base_path, bundle_path, audio_path):
    """Admit the original assembly/setup receipts before any installed execution."""
    assert type(assembly['schema']) is int and type(receipt['schema']) is int
    assert assembly['schema'] == receipt['schema'] == 1
    assert assembly['status'] == 'ASSEMBLED_NOT_QUALIFIED'
    assert assembly['installation_route'] == 'owner-local'
    assert assembly['setup_entrypoint'] == 'SetupOnThisPC.cmd'
    assert assembly['local_native_runtime'] == assembly['local_audio_runtime'] == 'NOT_TRANSFERRED'
    assert assembly['source_commit'] == receipt['source_commit'] == producer
    assert receipt['status'] == receipt['installation'] == receipt['audio'] == 'PASS'
    assert receipt['process_cleanup'] == 'CONFIRMED' and 'error' not in receipt
    assert receipt['source_tree'] == producer_tree
    assert assembly['manifest_sha256'] == receipt['source_manifest_sha256'] == base_sha
    assert receipt['installed_manifest_sha256'] == installed_sha
    for name, expected in (('source_bundle', base_path), ('bundle', bundle_path),
                           ('installed_python', bundle_path / '.venv/Scripts/python.exe'),
                           ('audio_runtime', audio_path), ('ffmpeg', audio_path / 'ffmpeg.exe')):
        actual = Path(receipt[name])
        assert actual.is_absolute() and '..' not in actual.parts
        assert actual.resolve(strict=True) == expected.resolve(strict=True), name
    assert Path(assembly['bundle']).resolve(strict=True) == base_path.resolve(strict=True)
    expected_steps = ('helper-venv', 'helper-pip', 'helper-wheel-install', 'native-prepare',
                      'native-attach', 'offline-install', 'local-audio')
    assert type(receipt['steps']) is list
    assert tuple(row['name'] for row in receipt['steps']) == expected_steps
    assert all(row['status'] == 'PASS' and type(row['exit_code']) is int and row['exit_code'] == 0
               for row in receipt['steps'])
    for manifest in (base, installed):
        assert manifest['source_commit'] == producer and manifest['source_tree'] == producer_tree
        assert manifest['bundled_python'] is True and manifest['bundled_ocr'] is True
        assert manifest['bundled_model'] is True and manifest['bundled_launcher'] is True
        assert not manifest.get('bundled_audio_runtime', False)
    assert base.get('bundled_native_runtime', False) is False
    assert installed.get('bundled_native_runtime') is True
    assert all(not name.startswith(('native-runtime/', 'audio-runtime/')) for name in base['files'])
    assert all(installed['files'].get(name) == digest for name, digest in base['files'].items())
    added = set(installed['files']) - set(base['files'])
    assert added and all(name.startswith('native-runtime/') for name in added)
    expected = dict(base, bundled_native_runtime=True, files=installed['files'])
    assert installed == expected, 'The local manifest changes more than the native supplement.'
    applications = [name for name in base['files']
                    if name.startswith('wheelhouse/universal_research_library-') and name.endswith('.whl')]
    assert len(applications) == 1
    wheel = applications[0]
    assert proof['source_commit'] == producer and proof['source_tree'] == producer_tree
    assert receipt['wheel_sha256'] == proof['wheel_sha256'] == base['files'][wheel]
    return wheel


def pinned_source_module(project, relative, name, bound):
    path = project / relative
    expected = bound['source_pins']['carr-library/' + relative]
    assert blob(held_read(path, 2 * 1024 * 1024)) == expected
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def owner_binding(project, build, work, bound):
    """Verify unchanged transfer B and actual installed I through their original receipts."""
    base, bundle, audio = build / 'transfer-base', work / 'bundle', work / 'audio/runtime'
    evidence = project / EVIDENCE_DIRECTORY
    snapshots = {}

    def snapshot(path, maximum=8 * 1024 * 1024):
        raw = held_read(path, maximum)
        snapshots[str(path)] = raw
        return raw

    assembly_raw = snapshot(evidence / 'assembly.json')
    assert assembly_raw == snapshot(build / 'assembly.json')
    setup_raw = snapshot(evidence / 'local-install-receipt.json')
    assert setup_raw == snapshot(work / 'local-install-receipt.json')
    base_raw = snapshot(base / 'bundle-manifest.json')
    assert base_raw == snapshot(evidence / 'transfer-base-manifest.json')
    installed_raw = snapshot(bundle / 'bundle-manifest.json')
    proof_raw = snapshot(base / 'application-source.json')
    assert proof_raw == snapshot(evidence / 'application-source.json')
    assert proof_raw == snapshot(bundle / 'application-source.json')
    assembly, receipt, original, installed, proof = map(owner_json,
        (assembly_raw, setup_raw, base_raw, installed_raw, proof_raw))
    base_sha = hashlib.sha256(base_raw).hexdigest()
    installed_sha = hashlib.sha256(installed_raw).hexdigest()
    wheel = owner_records(assembly, receipt, original, installed, proof,
        base_sha=base_sha, installed_sha=installed_sha,
        producer=bound['producer_commit'], producer_tree=bound['producer_tree'],
        base_path=base, bundle_path=bundle, audio_path=audio)
    installer_bytes = held_read(project / 'packaging/install_windows.py', 512 * 1024)
    assert installer_bytes == snapshot(base / 'install_windows.py', 512 * 1024)
    assert installer_bytes == snapshot(bundle / 'install_windows.py', 512 * 1024)
    verifier = pinned_source_module(project, 'packaging/install_windows.py', '_focused_owner_installer', bound)
    verifier.verify(base, manifest_bytes=base_raw)
    verifier.verify(bundle, manifest_bytes=installed_raw)
    delivery = pinned_source_module(project, 'packaging/create_delivery.py', '_focused_owner_delivery', bound)
    delivery._require_owner_local_setup(original)

    # This verifier is the exact admitted first-party module, not bundle-supplied code.
    import importlib
    native = importlib.import_module('carr_library.native_runtime')
    metadata = importlib.import_module('carr_library.native_file_metadata')
    for module, relative in ((native, 'src/carr_library/native_runtime.py'),
                             (metadata, 'src/carr_library/native_file_metadata.py')):
        assert held_read(Path(module.__file__), 2 * 1024 * 1024) == held_read(project / relative, 2 * 1024 * 1024)
    native_report = native.verify_native_runtime(bundle / 'native-runtime')
    inner_raw = snapshot(bundle / 'native-runtime' / native.MANIFEST)
    inner = owner_json(inner_raw)
    assert hashlib.sha256(inner_raw).hexdigest() == native_report['manifest_sha256']
    expected_native = {'native-runtime/' + name: digest for name, digest in inner['files'].items()}
    expected_native['native-runtime/' + native.MANIFEST] = native_report['manifest_sha256']
    assert set(inner['files']) == native.FILES
    assert installed['files'] == dict(original['files'], **expected_native)
    audio_verifier = pinned_source_module(project, 'src/carr_library/audio/runtime.py', '_focused_owner_audio', bound)
    audio_manifest = audio_verifier.verify_runtime(audio)
    assert receipt['audio_archive_sha256'] == audio_manifest['archive_sha256']
    assert receipt['audio_source_commit'] == audio_manifest['source_commit']
    assert receipt['audio_archive_sha256'] == audio_verifier.FFMPEG_ARCHIVE_SHA256
    assert receipt['audio_source_commit'] == audio_verifier.FFMPEG_SOURCE_COMMIT
    snapshot(audio / 'ffmpeg-runtime.json', 1024 * 1024)
    for path, raw in snapshots.items():
        assert held_read(Path(path), max(len(raw), 1)) == raw
    return {'scope': 'ORIGINAL_TRANSFER_B_TO_ACTUAL_OWNER_INSTALLED_I',
            'source_commit': bound['producer_commit'], 'source_tree': bound['producer_tree'],
            'base_manifest': {'bytes': len(base_raw), 'sha256': base_sha},
            'installed_manifest': {'bytes': len(installed_raw), 'sha256': installed_sha},
            'application_wheel': {'path': wheel, 'sha256': receipt['wheel_sha256']},
            'assembly_receipt_sha256': hashlib.sha256(assembly_raw).hexdigest(),
            'setup_receipt_sha256': hashlib.sha256(setup_raw).hexdigest(),
            'native_runtime': native_report,
            'audio_manifest_sha256': hashlib.sha256(snapshots[str(audio / 'ffmpeg-runtime.json')]).hexdigest(),
            'audio_archive_sha256': audio_manifest['archive_sha256'],
            'audio_runtime': str(audio), 'bundle': str(bundle),
            'transferred_supplemental_runtime': False, 'transferred_audio_runtime': False}


def verify_bundle(project, bundle, owner, bound):
    assert bundle == Path(owner['bundle'])
    assert held_read(bundle / 'install_windows.py', 512 * 1024) == held_read(project / 'packaging/install_windows.py', 512 * 1024)
    verifier = pinned_source_module(project, 'packaging/install_windows.py', '_focused_original_bundle_verifier', bound)
    raw = held_read(bundle / 'bundle-manifest.json', 8 * 1024 * 1024)
    assert {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()} == owner['installed_manifest']
    verifier.verify(bundle, manifest_bytes=raw)
    assert owner_json(raw)['source_commit'] == os.environ['GITHUB_SHA']
    return owner['installed_manifest']


_OWNER_COMMAND_RESOURCES = []


def execute_owner_setup_command(project, base, work, evidence, source_commit,
                                expected_base_manifest_sha256):
    """Run only the shipped owner CMD, after an independently admitted base hash.

    The private owner join reuses this exact source-owned function with its
    approved B hash and a separate evidence directory. It does not reuse an
    installation receipt or replace actual execution with source equality.
    """
    assert os.name == 'nt' and sys.version_info[:2] == (3, 11)
    project, base = (Path(path).resolve(strict=True) for path in (project, base))
    work, evidence = (Path(path).absolute() for path in (work, evidence))
    assert re.fullmatch('[0-9a-f]{40}', source_commit)
    assert re.fullmatch('[0-9a-f]{64}', expected_base_manifest_sha256)
    root = project.parent

    def git(*args):
        return subprocess.check_output(['git', *args], cwd=root).decode('ascii').strip()

    assert git('rev-parse', 'HEAD') == source_commit
    assert git('rev-parse', 'HEAD^') == PRODUCT
    producer_tree = git('rev-parse', 'HEAD^{tree}')
    assert Path(__file__).resolve(strict=True) == root / SELF_PATH
    assert blob(held_read(root / SELF_PATH, 128 * 1024)) == git('rev-parse', 'HEAD:' + SELF_PATH)
    assert not git('status', '--porcelain', '--untracked-files=no')
    assert not work.exists() and not work.is_symlink()
    assert not evidence.exists() and not evidence.is_symlink()
    for path in (work, evidence):
        assert path.is_absolute() and '..' not in path.parts
        assert not path.is_relative_to(base) and not base.is_relative_to(path)
    assert not evidence.is_relative_to(work) and not work.is_relative_to(evidence)
    # These are controlled CI output paths, never arbitrary CMD expressions.
    assert not any(char in str(work) for char in '%!^&|<>()\r\n"')
    raw = held_read(base / 'bundle-manifest.json', 8 * 1024 * 1024)
    assert hashlib.sha256(raw).hexdigest() == expected_base_manifest_sha256
    manifest = owner_json(raw)
    assert manifest['source_commit'] == source_commit and manifest['source_tree'] == producer_tree
    assert manifest.get('bundled_native_runtime', False) is False and manifest['bundled_audio_runtime'] is False
    pins = {name: git('rev-parse', 'HEAD:carr-library/' + name) for name in (
        'packaging/install_windows.py', 'packaging/create_delivery.py')}
    bound = {'source_pins': {'carr-library/' + name: value for name, value in pins.items()}}
    verifier = pinned_source_module(project, 'packaging/install_windows.py', '_owner_cmd_installer', bound)
    delivery = pinned_source_module(project, 'packaging/create_delivery.py', '_owner_cmd_delivery', bound)
    assert held_read(base / 'install_windows.py', 512 * 1024) == held_read(project / 'packaging/install_windows.py', 512 * 1024)
    verifier.verify(base, manifest_bytes=raw)
    delivery._require_owner_local_setup(manifest)
    selected = {SELF_PATH, 'carr-library/scripts/ci_check.py',
                'carr-library/src/carr_library/audio/capture_process.py',
                'carr-library/src/carr_library/audio/windows_job.py',
                'carr-library/src/carr_library/audio/capture_types.py',
                'carr-library/src/carr_library/audio/cleanup.py',
                'carr-library/packaging/create_delivery.py'}
    selected.update('carr-library/packaging/' + name for name in delivery.OWNER_LOCAL_SETUP_SOURCES.values())
    originals = {}
    for name in sorted(selected):
        data = held_read(root / name, 2 * 1024 * 1024)
        assert blob(data) == git('rev-parse', 'HEAD:' + name), name
        originals[name] = data
    driver = load_driver(project)
    owner = driver._process_owner()
    job_type = __import__(owner.__package__ + '.windows_job', fromlist=['JobProcess']).JobProcess
    cmd = (Path(os.environ['SystemRoot']) / 'System32/cmd.exe').resolve(strict=True)
    assert cmd.is_file()
    command = [str(cmd), '/d', '/c', '.\\SetupOnThisPC.cmd', '--output', str(work)]
    allowed = {'systemroot', 'windir', 'systemdrive', 'comspec', 'path', 'pathext',
               'temp', 'tmp', 'localappdata', 'appdata', 'programdata', 'userprofile',
               'homedrive', 'homepath', 'username', 'userdomain', 'processor_architecture',
               'number_of_processors'}
    environment = {key: value for key, value in os.environ.items() if key.casefold() in allowed}
    environment.update(PYTHONUTF8='1', PYTHONUNBUFFERED='1', PYTHONDONTWRITEBYTECODE='1',
                       PIP_DISABLE_PIP_VERSION_CHECK='1', SOURCE_DATE_EPOCH='315532800',
                       PYTHONHASHSEED='0', HF_HUB_DISABLE_IMPLICIT_TOKEN='1', HF_HUB_DISABLE_TELEMETRY='1')
    evidence.mkdir(parents=True, exist_ok=False)
    responses = evidence / 'responses.txt'
    write_new(responses, b'YES\r\n\r\n', 64)
    input_stream = responses.open('rb', buffering=0)
    log_path = evidence / 'command.log'
    log_stream = log_path.open('xb', buffering=0)
    retained = {'stdin': input_stream, 'stdout': log_stream, 'process': None}
    _OWNER_COMMAND_RESOURCES.append(retained)
    report = {'schema': 'resonance.owner-command/1', 'status': 'FAIL',
        'source_commit': source_commit, 'source_tree': producer_tree,
        'base_manifest_sha256': expected_base_manifest_sha256,
        'entrypoint': 'SetupOnThisPC.cmd', 'command': command, 'cwd': str(base),
        'stdin_mode': 'EXPLICIT_READ_ONLY_FILE', 'stdin_bytes': 7,
        'timeout_seconds': 1140, 'log_limit_bytes': 16 * 1024 * 1024,
        'process_type': None, 'pid': None, 'exit_code': None, 'process_cleanup': 'NOT_CONFIRMED',
        'errors': [], 'sources': {name: {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
                                  for name, data in originals.items()}}
    write_new(evidence / 'start.json', json_bytes(report), 1024 * 1024)
    primary, settled = None, False
    try:
        process = owner.start_owned_process(command, cwd=base, env=environment,
            stdin_file=input_stream, stdout=log_stream, stderr=log_stream)
        retained['process'] = process
        assert isinstance(process, job_type)
        report.update(process_type='JobProcess', pid=process.pid)
        deadline = time.monotonic() + report['timeout_seconds']
        while True:
            assert os.fstat(log_stream.fileno()).st_size <= report['log_limit_bytes'], 'Owner CMD log exceeded its bound.'
            code = process.poll()
            if code is not None:
                report['exit_code'] = code
                break
            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(command, report['timeout_seconds'])
            time.sleep(.05)
    except BaseException as error:
        primary = error
    finally:
        process = retained['process']
        try:
            if process is not None:
                assert owner.stop_owned_process(process) is True
            settled = True
            report['process_cleanup'] = 'CONFIRMED'
        except BaseException as error:
            if primary is None:
                primary = error
            else:
                primary.add_note('Owner command cleanup also failed: ' + repr(error))
        if settled:
            input_stream.close()
            log_stream.close()
            _OWNER_COMMAND_RESOURCES.remove(retained)
    try:
        assert settled, 'The owner process family has not confirmed shutdown.'
        log_raw = held_read(log_path, report['log_limit_bytes'])
        report['log'] = {'relative_path': 'command.log', 'bytes': len(log_raw),
                         'sha256': hashlib.sha256(log_raw).hexdigest()}
        sys.stdout.write(log_raw[-65536:].decode('utf-8', 'replace'))
        assert report['exit_code'] == 0, 'The actual owner command did not finish successfully.'
        assert held_read(base / 'bundle-manifest.json', 8 * 1024 * 1024) == raw
        assert not (base / '.venv').exists()
        verifier.verify(base, manifest_bytes=raw)
        bundle, audio = work / 'bundle', work / 'audio/runtime'
        installed_raw = held_read(bundle / 'bundle-manifest.json', 8 * 1024 * 1024)
        receipt_raw = held_read(work / 'local-install-receipt.json', 8 * 1024 * 1024)
        proof_raw = held_read(base / 'application-source.json', 1024 * 1024)
        assembly = owner_json(held_read(base.parent / 'assembly.json', 1024 * 1024))
        receipt, installed, proof = map(owner_json, (receipt_raw, installed_raw, proof_raw))
        owner_records(assembly, receipt, manifest, installed, proof,
            base_sha=expected_base_manifest_sha256, installed_sha=hashlib.sha256(installed_raw).hexdigest(),
            producer=source_commit, producer_tree=producer_tree, base_path=base, bundle_path=bundle, audio_path=audio)
        verifier.verify(bundle, manifest_bytes=installed_raw)
        for name, data in originals.items():
            assert held_read(root / name, 2 * 1024 * 1024) == data, name
        assert git('rev-parse', 'HEAD') == source_commit
        assert not git('status', '--porcelain', '--untracked-files=no')
        report.update(installed_manifest_sha256=hashlib.sha256(installed_raw).hexdigest(),
                      local_install_receipt_sha256=hashlib.sha256(receipt_raw).hexdigest(),
                      wheel_sha256=proof['wheel_sha256'], transfer_base_unchanged=True)
    except BaseException as error:
        if primary is None:
            primary = error
        else:
            primary.add_note('Owner command postcheck also failed: ' + repr(error))
    if primary is None:
        report['status'] = 'PASS'
    else:
        report['errors'].append({'type': type(primary).__name__, 'message': str(primary)})
    write_new(evidence / 'receipt.json', json_bytes(report), 1024 * 1024)
    if primary is not None:
        raise primary
    return report


def owner_command_mode(project, build, work):
    before = source_binding(project)
    evidence = project / EVIDENCE_DIRECTORY
    raw = held_read(evidence / 'assembly.json', 1024 * 1024)
    assert raw == held_read(build / 'assembly.json', 1024 * 1024)
    assembly = owner_json(raw)
    assert assembly['source_commit'] == before['producer_commit']
    report = execute_owner_setup_command(project, build / 'transfer-base', work,
        evidence / 'actual-owner-cmd', before['producer_commit'], assembly['manifest_sha256'])
    assert source_binding(project) == before
    print(json.dumps(report, sort_keys=True), flush=True)
    return 0

def retain_original_owner_wheel(project, build, work):
    """Retain the exact original tested wheel in the existing owner proof artifact."""
    before = source_binding(project)
    owner = owner_binding(project, build, work, before)
    evidence = project / EVIDENCE_DIRECTORY
    retained = {}

    def read_receipt(name, maximum=8 * 1024 * 1024):
        raw = held_read(evidence / name, maximum)
        retained[name] = raw
        return owner_json(raw)

    source = read_receipt('focused-source-cohort.json')
    installed = read_receipt('focused-installed-cohort.json')
    command = read_receipt('actual-owner-cmd/receipt.json')
    assembly = read_receipt('assembly.json')
    setup = read_receipt('local-install-receipt.json')
    proof = read_receipt('application-source.json')
    base = read_receipt('transfer-base-manifest.json')
    installed_manifest_raw = held_read(work / 'bundle/bundle-manifest.json', 8 * 1024 * 1024)
    assert hashlib.sha256(installed_manifest_raw).hexdigest() == owner['installed_manifest']['sha256']
    for mode, record in (('source', source), ('installed', installed)):
        assert record['status'] == 'PASS' and record['mode'] == mode
        assert record['producer_commit'] == before['producer_commit'] and record['producer_tree'] == before['producer_tree']
        assert record['module_blobs'] == MODULES
        assert len(record['records']) == 69 and record['collected'] == EXPECTED_COHORT_CASES
        assert record['skipped'] == 6 and record['passed'] == EXPECTED_COHORT_CASES - 6
        assert record['owner_before'] == record['owner_after'] == owner
    assert installed['exact_source_installed_case_identity'] is True
    source_cases = {case['nodeid']: case for row in source['records'] for case in row['cases']}
    installed_cases = {case['nodeid']: case for row in installed['records'] for case in row['cases']}
    assert len(source_cases) == len(installed_cases) == EXPECTED_COHORT_CASES and source_cases == installed_cases
    assert command['schema'] == 'resonance.owner-command/1' and command['status'] == 'PASS'
    assert command['source_commit'] == before['producer_commit'] and command['source_tree'] == before['producer_tree']
    assert command['entrypoint'] == 'SetupOnThisPC.cmd' and command['process_type'] == 'JobProcess'
    assert command['exit_code'] == 0 and command['process_cleanup'] == 'CONFIRMED'
    assert command['transfer_base_unchanged'] is True and command['errors'] == []
    assert command['base_manifest_sha256'] == owner['base_manifest']['sha256']
    assert command['installed_manifest_sha256'] == owner['installed_manifest']['sha256']
    assert command['local_install_receipt_sha256'] == owner['setup_receipt_sha256']
    assert base['source_commit'] == before['producer_commit'] and base['source_tree'] == before['producer_tree']
    original = Path(assembly['source_wheel']).resolve(strict=True)
    assert original.parent == (build / 'inputs/application').resolve(strict=True)
    assert original.name.startswith('universal_research_library-') and original.suffix == '.whl'
    wheel_raw = held_read(original, 64 * 1024 * 1024)
    checksum = hashlib.sha256(wheel_raw).hexdigest()
    assert checksum == owner['application_wheel']['sha256'] == proof['wheel_sha256'] == setup['wheel_sha256']
    wheel_relative = 'wheelhouse/' + original.name
    assert base['files'][wheel_relative] == checksum
    assert held_read(build / 'transfer-base' / wheel_relative, 64 * 1024 * 1024) == wheel_raw
    assert held_read(work / 'bundle' / wheel_relative, 64 * 1024 * 1024) == wheel_raw
    verifier = pinned_source_module(project, 'packaging/source_wheel.py', '_retained_owner_wheel_source', before)
    actual_proof = verifier.verify_application_wheel(original, project.parent, before['producer_commit'])
    assert actual_proof == proof
    assert actual_proof['payload_files'] == 561
    assert actual_proof['required_runtime_files'] == EXPECTED_INSTALLED_PYTHON_FILES
    assert actual_proof['wheel_sha256'] == checksum
    destination = evidence / 'tested-application-wheel'
    destination.mkdir(exist_ok=False)
    write_new(destination / original.name, wheel_raw, 64 * 1024 * 1024)
    proof_raw = json_bytes(dict(status='PASS', **actual_proof))
    write_new(evidence / 'source-wheel-proof.json', proof_raw, 1024 * 1024)
    write_new(evidence / 'installed-bundle-manifest.json', installed_manifest_raw, 8 * 1024 * 1024)
    assert held_read(original, 64 * 1024 * 1024) == wheel_raw
    assert owner_binding(project, build, work, before) == owner
    assert source_binding(project) == before
    for name, raw in retained.items():
        assert held_read(evidence / name, max(len(raw), 1)) == raw
    assert held_read(destination / original.name, 64 * 1024 * 1024) == wheel_raw
    assert held_read(evidence / 'source-wheel-proof.json', 1024 * 1024) == proof_raw
    assert held_read(evidence / 'installed-bundle-manifest.json', 8 * 1024 * 1024) == installed_manifest_raw

    def row(name, raw):
        return {'relative_path': name, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}

    run_id, attempt = int(os.environ['GITHUB_RUN_ID']), int(os.environ['GITHUB_RUN_ATTEMPT'])
    assert run_id > 0 and attempt > 0
    assert os.environ['GITHUB_JOB'] == 'owner-install'
    report = {
        'schema': 'resonance.owner-tested-wheel/1', 'status': 'PASS',
        'source_commit': before['producer_commit'], 'source_tree': before['producer_tree'],
        'source_run_id': run_id, 'source_run_attempt': attempt, 'source_job': 'owner-install',
        'source_job_name': 'Windows x64 / real owner setup and transferred base',
        'source_workflow': '.github/workflows/resonance-owner-install.yml',
        'base_manifest_sha256': owner['base_manifest']['sha256'],
        'installed_manifest_sha256': owner['installed_manifest']['sha256'],
        'base_manifest': row('transfer-base-manifest.json', retained['transfer-base-manifest.json']),
        'installed_manifest': row('installed-bundle-manifest.json', installed_manifest_raw),
        'wheel': row('tested-application-wheel/' + original.name, wheel_raw),
        'source_wheel_proof': row('source-wheel-proof.json', proof_raw),
        'application_source': row('application-source.json', retained['application-source.json']),
        'assembly_receipt': row('assembly.json', retained['assembly.json']),
        'local_install_receipt': row('local-install-receipt.json', retained['local-install-receipt.json']),
        'focused_source_receipt': row('focused-source-cohort.json', retained['focused-source-cohort.json']),
        'focused_installed_receipt': row('focused-installed-cohort.json', retained['focused-installed-cohort.json']),
        'owner_command_receipt': row('actual-owner-cmd/receipt.json', retained['actual-owner-cmd/receipt.json']),
        'payload_files': actual_proof['payload_files'], 'required_runtime_files': actual_proof['required_runtime_files'],
        'scope': 'ORIGINAL_WHEEL_FROM_UNCHANGED_TRANSFER_B_AND_ACTUAL_OWNER_INSTALLED_I',
        'consumer_admission': 'REQUIRES_FINAL_SUCCESS_OF_THIS_EXACT_OWNER_RUN_AND_JOB',
        'wheel_rebuilt_for_retention': False, 'transferred_supplemental_runtime': False,
        'transferred_ffmpeg': False, 'private_component_qualification': 'NOT_RUN',
    }
    write_new(evidence / 'tested-application-wheel.json', json_bytes(report), 1024 * 1024)
    print(json.dumps(report, sort_keys=True), flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--mode', choices=('source', 'installed', 'owner-cmd', 'retain-wheel'), required=True)
    parser.add_argument('--bundle', type=Path)
    parser.add_argument('--owner-build', type=Path, required=True)
    parser.add_argument('--owner-work', type=Path, required=True)
    args = parser.parse_args()
    project = args.project.resolve(strict=True)
    assert os.name == 'nt' and sys.version_info[:2] == (3, 11)
    if args.mode in ('owner-cmd', 'retain-wheel'):
        assert args.bundle is None
        build = args.owner_build.resolve(strict=True)
        work = args.owner_work.absolute()
        if args.mode == 'owner-cmd':
            return owner_command_mode(project, build, work)
        return retain_original_owner_wheel(project, build, work.resolve(strict=True))
    assert (args.bundle is not None) == (args.mode == 'installed')
    bundle = None if args.bundle is None else args.bundle.resolve(strict=True)
    owner_build = args.owner_build.resolve(strict=True)
    owner_work = args.owner_work.resolve(strict=True)
    assert owner_build != owner_work and not owner_build.is_relative_to(owner_work)
    assert not owner_work.is_relative_to(owner_build)
    assert bundle is None or bundle == owner_work / 'bundle'
    output = project / EVIDENCE_DIRECTORY / ('focused-' + args.mode + '-cohort')
    output.mkdir()
    before = source_binding(project)
    driver = load_driver(project)
    original_owner = owner_binding(project, owner_build, owner_work, before)
    audio_runtime = Path(original_owner['audio_runtime'])
    original_installed = None
    original_seal = None
    if bundle is not None:
        assert Path(sys.executable).resolve(strict=True).is_relative_to(bundle / '.venv')
        original_seal = verify_bundle(project, bundle, original_owner, before)
        original_installed = installed_identity(project, bundle, driver)
    report = {'schema': 'resonance.canonical-focused-cohort/1', 'status': 'FAIL',
        'mode': args.mode, 'producer_commit': before['producer_commit'],
        'producer_tree': before['producer_tree'], 'product_parent': PRODUCT,
        'module_blobs': MODULES, 'workers': WORKERS, 'original_module_deadline_seconds': 600,
        'records': [], 'errors': [], 'installed_identity': original_installed,
        'bundle_before': original_seal, 'owner_before': original_owner,
        'historical_failures': 'PRESERVED',
        'native_model_quality': 'NOT_QUALIFIED'}
    primary = None
    try:
        with ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix='focused-required-suite') as executor:
            futures = {executor.submit(run_module, index, module, project, output, args.mode, driver, bundle, audio_runtime): module
                       for index, module in enumerate(MODULES)}
            for future in as_completed(futures):
                report['records'].append(future.result())
        report['records'].sort(key=lambda row: row['module'])
        assert len(report['records']) == len(MODULES) == 69
        assert {row['module'] for row in report['records']} == set(MODULES)
        assert all(row['status'] == 'PASS' for row in report['records'])
        all_cases = [case for row in report['records'] for case in row['cases']]
        nodes = [case['nodeid'] for case in all_cases]
        assert len(nodes) == len(set(nodes))
        predecessor_nodes = verify_current_case_identity(nodes)
        report['retained_original_cohort_cases'] = 3408
        report['retained_predecessor_cohort_cases'] = 3420
        report['retained_immediate_owner_cohort_cases'] = 3441
        report['current_cohort_node_sha256'] = CURRENT_CASE_EXTENSION['current_sha256']
        current_audio_nodes = sorted(case['nodeid'] for row in report['records']
                                   if row['module'] in SEVEN_MODULES for case in row['cases'])
        assert len(current_audio_nodes) == CASE_RETENTION['current_audio_cases']
        current_audio_encoded = json.dumps(current_audio_nodes, ensure_ascii=True, separators=(',', ':')).encode('ascii')
        assert hashlib.sha256(current_audio_encoded).hexdigest() == CASE_RETENTION['current_audio_sha256']
        report['current_audio_cases'] = len(current_audio_nodes)
        report['current_audio_node_sha256'] = CASE_RETENTION['current_audio_sha256']
        retained_audio_nodes = sorted(node for node in current_audio_nodes if node in predecessor_nodes)
        assert len(retained_audio_nodes) == 1006
        encoded = json.dumps(retained_audio_nodes, ensure_ascii=True, separators=(',', ':')).encode('ascii')
        assert hashlib.sha256(encoded).hexdigest() == RETAINED_AUDIO_NODE_SHA256
        report['retained_audio_cases'] = 1006
        report['retained_audio_node_sha256'] = RETAINED_AUDIO_NODE_SHA256
        final_nodes = sorted(case['nodeid'] for row in report['records']
                             if row['module'] in FINAL_REGRESSION_MODULES for case in row['cases'])
        assert len(final_nodes) == 142
        final_encoded = json.dumps(final_nodes, ensure_ascii=True, separators=(',', ':')).encode('ascii')
        assert hashlib.sha256(final_encoded).hexdigest() == FINAL_REGRESSION_NODE_SHA256
        report['final_regression_cases'] = 142
        report['final_regression_node_sha256'] = FINAL_REGRESSION_NODE_SHA256
        assert len(all_cases) == EXPECTED_COHORT_CASES
        report['collected'] = len(all_cases)
        report['passed'] = sum(row['outcome'] == 'PASSED' for row in all_cases)
        report['skipped'] = sum(row['outcome'] == 'SKIPPED' for row in all_cases)
        assert report['skipped'] == 6 and report['passed'] == report['collected'] - 6
        if args.mode == 'installed':
            source = json.loads(held_read(project / EVIDENCE_DIRECTORY / 'focused-source-cohort.json', MAX_REPORT))
            assert source['status'] == 'PASS' and source['mode'] == 'source'
            assert source['producer_commit'] == before['producer_commit'] and source['producer_tree'] == before['producer_tree']
            assert source['module_blobs'] == MODULES
            assert source['owner_before'] == source['owner_after'] == original_owner
            expected = {case['nodeid']: case for row in source['records'] for case in row['cases']}
            assert len(expected) == source['collected']
            actual = {case['nodeid']: case for case in all_cases}
            assert actual == expected, 'Installed whole-module nodes/outcomes differ from this exact source execution.'
            report['exact_source_installed_case_identity'] = True
    except BaseException as error:
        primary = error
        report['errors'].append({'boundary': 'whole-module-execution', 'type': type(error).__name__, 'message': str(error)})
    finally:
        try:
            assert source_binding(project) == before
            report['unchanged_production_files'] = EXPECTED_PRODUCTION_FILES
            report['unchanged_production_python_files'] = EXPECTED_PRODUCTION_PYTHON_FILES
            report['owner_after'] = owner_binding(project, owner_build, owner_work, before)
            assert report['owner_after'] == original_owner
            if bundle is not None:
                assert installed_identity(project, bundle, driver) == original_installed
                report['bundle_after'] = verify_bundle(project, bundle, original_owner, before)
                assert report['bundle_after'] == original_seal
                report['installed_package_and_original_complete_seal'] = 'UNCHANGED'
        except BaseException as error:
            report['errors'].append({'boundary': 'post-execution-identity', 'type': type(error).__name__, 'message': str(error)})
            if primary is None:
                primary = error
            else:
                primary.add_note('Post-execution identity also failed: ' + type(error).__name__)
        if primary is None and not report['errors']:
            report['status'] = 'PASS'
        try:
            write_new(project / EVIDENCE_DIRECTORY / ('focused-' + args.mode + '-cohort.json'), json_bytes(report), MAX_REPORT)
            print(json.dumps({key: value for key, value in report.items() if key not in ('records', 'module_blobs')},
                             sort_keys=True), flush=True)
        except BaseException as retention_error:
            if primary is None:
                raise
            primary.add_note('Final receipt retention also failed: ' + type(retention_error).__name__)
    if primary is not None:
        raise primary
    return 0


if __name__ == '__main__':
    raise SystemExit(source_diagnostics_main() if sys.argv[1:2] == ['--source-diagnostics'] else main())
