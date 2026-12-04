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

PRODUCT = '6403a458f09ea13ffa014b695a0cc1d922e6d20c'
PRODUCT_TREE = 'bb32007fc479fd00ba7ba9fae5a3d3acc6def7a7'
DRIVER_BLOB = 'e23c81a2ed369498cb2eb5e098a3b75e3510e9c8'
MODULES = json.loads(r'''{"tests/assistant/test_res06_real_studio_production.py":"d5acc3204f20d79b4fdb29f814f3e3804712cbf0","tests/assistant/test_res06_render_stop_contract.py":"162a5d2b77207b9bbf24b9bedb5c6e264e65d211","tests/audio/test_clip_crossfade.py":"49657bbabc419a45725f4cce1dd48f4119da75cd","tests/audio/test_dordiai_native_child.py":"8992da753b66357d1d13c902c8376476aaf7e963","tests/audio/test_engine_boundaries.py":"762d52231e2ff9568b6815b45ebc0125c80615e5","tests/audio/test_engine_profiles.py":"b62cdd1abc44ba987aa73ac411f3a2ac24c3d986","tests/audio/test_engine_registry_transaction.py":"10fdae75dbee50dbab0de41c7b502c5034fe0576","tests/audio/test_engines.py":"5dfa01be41e120b800f1bd2edd42f2612f056136","tests/audio/test_kx47_omnivoice.py":"605a5574c622ed548eb865d76a9c2d2278044b96","tests/audio/test_local_setup_runtime.py":"b2c1440e43017170de820ca88e9c14ca2bdd0dd2","tests/audio/test_model_manifest.py":"8e950bf86c48858250fac5cdb33f70b65f12d4ed","tests/audio/test_omnivoice_avx2_admission.py":"c0f61846f31d82098dcb4250020693252e41f622","tests/audio/test_omnivoice_avx2_contract.py":"9f4803a58cb5dd79e5182c72cc4ac393a7378507","tests/audio/test_omnivoice_avx2_handoff.py":"cd8c9270f8c3c200f30cb5c8800937819f6f7dd5","tests/audio/test_omnivoice_avx2_legacy_compatibility.py":"3db4203d46b7390b4bd1192ea7027bc659098538","tests/audio/test_omnivoice_cpu_runtime.py":"db0c586c522ab7b1a0c7f22379e2314c710f9f6b","tests/audio/test_omnivoice_output_signal.py":"c72c8f07565933c909fa052d74095afe9eaf5548","tests/audio/test_omnivoice_profile_cancel.py":"8c877b8eef5bcda9273e8254b07b6fe53c1189d0","tests/audio/test_omnivoice_runtime_inventory.py":"c3cb66d503046f32dc232aa1f140066fe24c3b90","tests/audio/test_production_integrity.py":"53bfda2b544824d48032c5bd2a9de524a6ac00c9","tests/audio/test_production.py":"0fff9a0bd6147de3bb946fefce0b3abb2967060f","tests/audio/test_res01_copy_enrollment.py":"5fdbcfbcebba1b4c349e90f22df21036876b7986","tests/audio/test_res01_dialog_manifest_authority.py":"c0fac69e0aaaaa12283dad57ca462f63e32758b6","tests/audio/test_res01_omnivoice_final_admission.py":"c3836fbbda7b32074abf171048f2c036e4de8135","tests/audio/test_res02_engine_unavailable_status.py":"9ea7fc8039256b5e81f0f9158711481c4e1affbe","tests/audio/test_res03_master_playback_preflight.py":"c144f3020ec853af15ffb1512fe0af7ce0e61d55","tests/audio/test_res03_speech_boundaries.py":"1fe11e89f3beb70966920af809cf49d9e59e6390","tests/audio/test_res04_output_inventory.py":"873a5f3c0e3968632a85c6b928bc9993b4e497d8","tests/audio/test_res05_encoded_production.py":"b22021877e7c5410b50e2f7429d2758e9a30b483","tests/audio/test_res12_audio_snapshot_reads.py":"fd9c32e31f3a0cf761914437a8627f6c131c4cde","tests/audio/test_voice_profile_exchange.py":"33ff32e5d9eae835dedddf6295efa34ed7245997","tests/audio/test_voice_profiles.py":"162e0604ede78bd5bf544db97da58b47c08c2c30","tests/packaging/test_installer_launcher_streams.py":"05e82095598a827281839c390c4c3916d3d1715c","tests/packaging/test_prepare_omnivoice_avx2_toolkit.py":"c722fa5e478320672ae6272b90715a4d14c07aaa","tests/reader/test_live_playback_controls.py":"01c16bdb9cd9fa21fbe23e7a2caffd05661ac4b0","tests/reader/test_live_speech.py":"d5a4b6b0791dab1f68f71bb5a4934b4abfdac704","tests/reader/test_omnivoice_avx2_lease_routing.py":"80c8b5b2da39bddad908acdfe21992c4745bb546","tests/reader/test_res02_live_source_boundaries.py":"dd793e5d1b2c224c16ac9b2e76929da37c25979f","tests/reader/test_res02_live_transport.py":"38a54e4d393a6ac6bc22aed9748833c7c343ef28","tests/reader/test_res02_long_language_route.py":"e06e315c1b345d82ad0880fd4c97e789749f18da","tests/reader/test_res02_native_newlines.py":"a512fd042b3c7c1083719ed6572bb40cc4596635","tests/reader/test_res02_speech_commit_guard.py":"c4c74c92227edad089dda86b81550aa8e0159d74","tests/reader/test_utterance_boundaries.py":"01230eeebc1f83eb93ff90b8dab34ebcb5e63fc2","tests/storage/test_voice_profile_backup.py":"ee89861cc24ea33fe82bafcc9b59790f4ca2c587","tests/ui/test_api_connections_locale.py":"f74d4f0edb6b582f2129a0ae3c5b07778878f554","tests/ui/test_api_connections.py":"0b0872fd5871c0a671be2a8652d880ac3c5d6325","tests/ui/test_audio_studio.py":"bea3fcf3820c2965638432f7ae2e07af03a578d0","tests/ui/test_engine_settings.py":"fbcf800e01444767099a5500d425b91645bd1b2d","tests/ui/test_managed_voice_profiles.py":"142d0d66c15f77d8e7651ad9541861b41890bace","tests/ui/test_omnivoice_toolkit_setup.py":"6a96fdf23fc04f9d2dbe954d2658966c89faad6a","tests/ui/test_res13_engine_locale.py":"0aae9c619f6480392db3c9acd40ab5b695fe4a66","tests/ui/test_res13_engine_projection.py":"198ace23e7f0578926ba4491a28d0fa524af5f02","tests/ui/test_res13_studio_action_locale.py":"f4cbd21b954769da471830d9186254c4ef5967f4","tests/ui/test_studio_control_language.py":"e3e152409aa43f4251a4799ffe7edddd2374a7a9","tests/packaging/test_local_model_setup.py":"5166b1e93de16e962cb06fc63d362f5fa33dc522","tests/test_transcription_diarization.py":"fe0f4d54223c70ae2dfe38c92b3d709cb8f93493","tests/e2e/test_res06_local_llm_wait.py":"43be96c8e71d16bde7becfad1f57418742352f16","tests/e2e/test_provider_transport_boundaries.py":"e3d25f498f1314bbea0a16dc4d0c501d6e23fbf0","tests/assistant/test_res06_prompt_studio_contract.py":"5204ca9e8f68f66307df7320ef4d7a2e3d318661","tests/assistant/test_local_llm.py":"6df217bd1df49f73f5270368ebef341efece25fe","tests/assistant/test_planning_handlers.py":"3178c8149f24cc820848ac0f3f77220a18de8056","tests/assistant/test_res06_proposal_review_source.py":"2bbe0f3e55d2c1b7bc3c5ab3356c21c2fb5c89cd","tests/assistant/test_res06_final_review_admission.py":"e485421da80fb5229b758371add51a676a4b5268","tests/assistant/test_res06_proposal_authority.py":"d401ba945c4aeb0c2e7e7a847e11abb1eb21c159","tests/assistant/test_res09_local_header_budget.py":"6cf52c02cff4ea6e6dbb25afdbbe4e4b49cdad77","tests/audio/test_res01_named_openvoice_output_authority.py":"c99d7911853ae61bbcbfe12afbbbc7aff7ec15f2","tests/ui/test_res12_save_revision.py":"550f459c52db6d2c7ca57c8a5a2fe1d78f727ec8","tests/audio/test_res04_consolidation_receipt_bounds.py":"0fe24637bbc164ebf6c6819fa9523f02eb3658b0","tests/packaging/test_ci_check_spawn_origins.py":"b75ec9a731cf71532be96d6a1aac5113bc2b05c7"}''')
KNOWN_COUNTS = json.loads(r'''{"tests/ui/test_api_connections.py":5,"tests/ui/test_api_connections_locale.py":18,"tests/packaging/test_installer_launcher_streams.py":5,"tests/audio/test_dordiai_native_child.py":36,"tests/audio/test_local_setup_runtime.py":40,"tests/packaging/test_prepare_omnivoice_avx2_toolkit.py":49,"tests/audio/test_omnivoice_avx2_contract.py":70,"tests/audio/test_omnivoice_avx2_admission.py":51,"tests/audio/test_omnivoice_avx2_handoff.py":22,"tests/ui/test_omnivoice_toolkit_setup.py":18,"tests/audio/test_res01_dialog_manifest_authority.py":135,"tests/audio/test_omnivoice_avx2_legacy_compatibility.py":11,"tests/reader/test_omnivoice_avx2_lease_routing.py":6,"tests/audio/test_clip_crossfade.py":56,"tests/audio/test_omnivoice_output_signal.py":91,"tests/audio/test_res01_copy_enrollment.py":17,"tests/audio/test_res01_omnivoice_final_admission.py":31,"tests/audio/test_res03_master_playback_preflight.py":742,"tests/audio/test_res04_output_inventory.py":51,"tests/audio/test_res12_audio_snapshot_reads.py":18,"tests/assistant/test_res06_render_stop_contract.py":8,"tests/packaging/test_local_model_setup.py":35,"tests/test_transcription_diarization.py":94,"tests/e2e/test_res06_local_llm_wait.py":28,"tests/e2e/test_provider_transport_boundaries.py":12,"tests/assistant/test_res06_prompt_studio_contract.py":222,"tests/assistant/test_local_llm.py":124,"tests/assistant/test_planning_handlers.py":42,"tests/assistant/test_res06_proposal_review_source.py":33,"tests/assistant/test_res06_final_review_admission.py":7,"tests/assistant/test_res06_proposal_authority.py":17,"tests/assistant/test_res09_local_header_budget.py":24,"tests/audio/test_res01_named_openvoice_output_authority.py":31,"tests/ui/test_res12_save_revision.py":45,"tests/audio/test_res04_consolidation_receipt_bounds.py":33,"tests/packaging/test_ci_check_spawn_origins.py":3}''')
SEVEN_MODULES = tuple(json.loads(r'''["tests/audio/test_clip_crossfade.py","tests/audio/test_omnivoice_output_signal.py","tests/audio/test_res01_copy_enrollment.py","tests/audio/test_res01_omnivoice_final_admission.py","tests/audio/test_res03_master_playback_preflight.py","tests/audio/test_res04_output_inventory.py","tests/audio/test_res12_audio_snapshot_reads.py"]'''))
EXPECTED_SKIPS = json.loads(r'''{"tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[fifo-json]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[fifo-payload]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[fifo-snapshot]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[symlink-json]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[symlink-payload]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[symlink-snapshot]":"POSIX FIFO/symlink race"}''')
RETAINED_AUDIO_NODE_SHA256 = '334ce5196a4a63c14fa190b88d6e9eb67298ee1dcf679902c7f727b136862667'
LOOPBACK_MODULES = frozenset(('tests/assistant/test_res06_real_studio_production.py',
                              'tests/packaging/test_local_model_setup.py',
                              'tests/assistant/test_res06_proposal_authority.py'))
FINAL_REGRESSION_MODULES = ('tests/audio/test_res01_named_openvoice_output_authority.py', 'tests/ui/test_res12_save_revision.py', 'tests/audio/test_res04_consolidation_receipt_bounds.py', 'tests/packaging/test_ci_check_spawn_origins.py')
FINAL_REGRESSION_NODE_SHA256 = '16b56342f530b0472ac4c064aea672ec5cc5d6be0e0e458893617cb6ead54b0d'
MAX_XML = 8 * 1024 * 1024
MAX_REPORT = 8 * 1024 * 1024
WORKERS = 2
SELF_PATH = '.github/scripts/run_canonical_focused_cohort.py'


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
    raw = held_read(project / 'ci-results/focused-source-binding.json', 2 * 1024 * 1024)
    bound = json.loads(raw)
    assert bound['status'] == 'SOURCE_BOUND'
    assert bound['producer_commit'] == os.environ['GITHUB_SHA']
    assert bound['composed_parent'] == PRODUCT and bound['composed_tree'] == PRODUCT_TREE
    assert bound['production_count'] == 566 and bound['production_python_count'] == 491
    assert len(bound['production_files']) == 566 and len(MODULES) == 69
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


def run_module(index, module, project, output, mode, driver, bundle):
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
        environment['CARR_FFMPEG'] = str(bundle / 'audio-runtime/ffmpeg.exe')
        environment['PATH'] = os.pathsep.join((str(bundle / 'audio-runtime'), str(bundle / 'ocr'), environment.get('PATH', '')))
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
    assert checked == 489
    return {'python': str(Path(sys.executable).resolve(strict=True)),
            'package_roots': {key: str(path) for key, path in selected.items()},
            'declared_python_files': checked}


def verify_bundle(project, bundle):
    assert held_read(bundle / 'install_windows.py', 512 * 1024) == held_read(project / 'packaging/install_windows.py', 512 * 1024)
    spec = importlib.util.spec_from_file_location('_focused_original_bundle_verifier', bundle / 'install_windows.py')
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    verifier.verify(bundle)
    manifest = held_read(bundle / 'bundle-manifest.json', 8 * 1024 * 1024)
    assert json.loads(manifest)['source_commit'] == os.environ['GITHUB_SHA']
    assert manifest == held_read(project / 'ci-results/tested-bundle-metadata/bundle-manifest.json', 8 * 1024 * 1024)
    return {'bytes': len(manifest), 'sha256': hashlib.sha256(manifest).hexdigest()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--mode', choices=('source', 'installed'), required=True)
    parser.add_argument('--bundle', type=Path)
    args = parser.parse_args()
    project = args.project.resolve(strict=True)
    assert os.name == 'nt' and sys.version_info[:2] == (3, 11)
    assert (args.bundle is not None) == (args.mode == 'installed')
    bundle = None if args.bundle is None else args.bundle.resolve(strict=True)
    output = project / 'ci-results' / ('focused-' + args.mode + '-cohort')
    output.mkdir()
    before = source_binding(project)
    driver = load_driver(project)
    original_installed = None
    original_seal = None
    if bundle is not None:
        assert Path(sys.executable).resolve(strict=True).is_relative_to(bundle / '.venv')
        original_seal = verify_bundle(project, bundle)
        original_installed = installed_identity(project, bundle, driver)
    report = {'schema': 'resonance.canonical-focused-cohort/1', 'status': 'FAIL',
        'mode': args.mode, 'producer_commit': before['producer_commit'],
        'producer_tree': before['producer_tree'], 'product_parent': PRODUCT,
        'module_blobs': MODULES, 'workers': WORKERS, 'original_module_deadline_seconds': 600,
        'records': [], 'errors': [], 'installed_identity': original_installed,
        'bundle_before': original_seal, 'historical_failures': 'PRESERVED',
        'native_model_quality': 'NOT_QUALIFIED'}
    primary = None
    try:
        with ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix='focused-required-suite') as executor:
            futures = {executor.submit(run_module, index, module, project, output, args.mode, driver, bundle): module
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
        retained_audio_nodes = sorted(case['nodeid'] for row in report['records']
                                  if row['module'] in SEVEN_MODULES for case in row['cases'])
        assert len(retained_audio_nodes) == 1006
        encoded = json.dumps(retained_audio_nodes, ensure_ascii=True, separators=(',', ':')).encode('ascii')
        assert hashlib.sha256(encoded).hexdigest() == RETAINED_AUDIO_NODE_SHA256
        report['retained_audio_cases'] = 1006
        report['retained_audio_node_sha256'] = RETAINED_AUDIO_NODE_SHA256
        final_nodes = sorted(case['nodeid'] for row in report['records']
                             if row['module'] in FINAL_REGRESSION_MODULES for case in row['cases'])
        assert len(final_nodes) == 112
        final_encoded = json.dumps(final_nodes, ensure_ascii=True, separators=(',', ':')).encode('ascii')
        assert hashlib.sha256(final_encoded).hexdigest() == FINAL_REGRESSION_NODE_SHA256
        report['final_regression_cases'] = 112
        report['final_regression_node_sha256'] = FINAL_REGRESSION_NODE_SHA256
        report['collected'] = len(all_cases)
        report['passed'] = sum(row['outcome'] == 'PASSED' for row in all_cases)
        report['skipped'] = sum(row['outcome'] == 'SKIPPED' for row in all_cases)
        assert report['skipped'] == 6 and report['passed'] == report['collected'] - 6
        if args.mode == 'installed':
            source = json.loads(held_read(project / 'ci-results/focused-source-cohort.json', MAX_REPORT))
            assert source['status'] == 'PASS' and source['mode'] == 'source'
            assert source['producer_commit'] == before['producer_commit'] and source['producer_tree'] == before['producer_tree']
            assert source['module_blobs'] == MODULES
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
            report['unchanged_production_files'] = 566
            report['unchanged_production_python_files'] = 491
            if bundle is not None:
                assert installed_identity(project, bundle, driver) == original_installed
                report['bundle_after'] = verify_bundle(project, bundle)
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
            write_new(project / 'ci-results' / ('focused-' + args.mode + '-cohort.json'), json_bytes(report), MAX_REPORT)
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
    raise SystemExit(main())
