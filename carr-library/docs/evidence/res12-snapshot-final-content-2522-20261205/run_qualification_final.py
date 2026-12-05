"""Capture the original two-case proof and directly affected whole modules."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
SOURCE = HERE / 'source'
PYTHON = '/workspace/scratch/638a3b4903a2/test-env/bin/python'
PATHS = [
    'carr-library/src/carr_library/audio/backup.py',
    'carr-library/src/carr_library/ui/audio_studio.py',
    'carr-library/tests/audio/test_res12_snapshot_native_stamp.py',
    'carr-library/tests/ui/test_res13_project_lifecycle_locale.py',
    'carr-library/tests/audio/test_project_backup_publication.py',
]
MODULES = [
    'test_clip_consolidation.py', 'test_input_asset_backup.py', 'test_legacy_playlist.py',
    'test_managed_playback_queue.py', 'test_marker_consumers.py', 'test_project_backup.py',
    'test_project_backup_publication.py', 'test_res12_audio_inventory.py',
    'test_res12_audio_snapshot_reads.py', 'test_res12_backup_metadata_admission.py',
    'test_res12_manifest_close.py', 'test_res12_project_restore_close.py',
    'test_res12_restore_metadata_binding.py', 'test_res12_restore_tree_integrity.py',
    'test_res12_snapshot_metadata_routes.py', 'test_res12_snapshot_native_stamp.py',
    'test_res12_snapshot_stage_cleanup.py', 'test_res12_snapshot_stage_ownership.py',
    'test_res12_stage_close.py', 'test_res12_written_snapshot.py', 'test_windows_fsync.py',
]


def git(*args):
    return subprocess.check_output(['git', *args], cwd=SOURCE, text=True).strip()


def blobs():
    return {path: git('hash-object', path) for path in PATHS}


def main(name):
    before = blobs()
    environment = {
        'PYTHONPATH': str(SOURCE / 'carr-library/src') + ':' + str(SOURCE / 'carr-library'),
        'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1', 'PYTHONDONTWRITEBYTECODE': '1',
    }
    temporary_root = Path(os.environ.get('SNAPSHOT_QUAL_TEMP_ROOT', str(HERE)))
    if temporary_root != HERE:
        environment['TMPDIR'] = str(temporary_root)
    command = [PYTHON, '-B', '-m', 'pytest', '-q', '--tb=short', '-ra', '-p', 'no:cacheprovider']
    if name == 'fixed-original':
        fixed = HERE / 'fixed-proof'
        fixed.mkdir(exist_ok=True)
        wrapper = (HERE / 'test_snapshot_stable_stamp_repro.py').read_text()
        wrapper = wrapper.replace('HERE = Path(__file__).resolve().parent',
                                  'HERE = Path(__file__).resolve().parent.parent')
        wrapper = wrapper.replace('"production_changed": False', '"production_changed": True')
        wrapper = wrapper.replace('Production source and the original fixture body are unchanged.',
                                  'The original fixture body is unchanged; production is the candidate below.')
        wrapper = wrapper.replace('"source": "41287d861d2d4c62085d4d04096d5d8a7d818eef",',
                                  '"base_source": "41287d861d2d4c62085d4d04096d5d8a7d818eef",\n'
                                  '            "candidate_backup_blob": ' + repr(before[PATHS[0]]) + ',')
        (fixed / 'test_snapshot_stable_stamp_repro.py').write_text(wrapper)
        command.extend(['-s', '--confcutdir=' + str(HERE), str(fixed / 'test_snapshot_stable_stamp_repro.py')])
        cwd = HERE
    elif name in ('affected-whole', 'affected-whole-complete', 'affected-whole-capacity', 'affected-whole-final'):
        command.extend('tests/audio/' + path for path in MODULES)
        command.append('tests/ui/test_res13_project_lifecycle_locale.py')
        cwd = SOURCE / 'carr-library'
    else:
        raise ValueError(name)
    command.extend(['--basetemp=' + str(temporary_root / ('snapshot-2522-pytest-' + name)),
                    '--junitxml=' + str(HERE / (name + '.xml'))])
    free_before = shutil.disk_usage(temporary_root).free
    start = time.monotonic()
    run = subprocess.run(command, cwd=cwd, env={**os.environ, **environment},
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (HERE / (name + '.log')).write_bytes(run.stdout)
    after = blobs()
    cases = ET.parse(HERE / (name + '.xml')).getroot().findall('.//testcase')
    counts = {kind: sum(case.find(kind) is not None for case in cases)
              for kind in ('failure', 'error', 'skipped')}
    counts['total'] = len(cases)
    counts['passed'] = len(cases) - sum(counts[kind] for kind in ('failure', 'error', 'skipped'))
    receipt = {'name': name, 'base_source': git('rev-parse', 'HEAD'),
               'base_tree': git('rev-parse', 'HEAD^{tree}'), 'candidate_file_blobs': before,
               'source_unchanged_during_execution': before == after,
               'command': command, 'cwd': str(cwd), 'environment': environment,
               'python': subprocess.check_output([PYTHON, '--version'], text=True).strip(),
               'temporary_root': str(temporary_root), 'temporary_free_before': free_before,
               'temporary_free_after': shutil.disk_usage(temporary_root).free,
               'returncode': run.returncode, 'elapsed_seconds': round(time.monotonic() - start, 3),
               'log_sha256': hashlib.sha256(run.stdout).hexdigest(),
               'xml_sha256': hashlib.sha256((HERE / (name + '.xml')).read_bytes()).hexdigest(),
               'counts': counts, 'native_windows': 'NOT_RUN', 'installed': 'NOT_RUN'}
    (HERE / (name + '-receipt.json')).write_text(json.dumps(receipt, indent=2) + '\n')
    print(json.dumps(receipt, indent=2), flush=True)
    print(run.stdout.decode(errors='replace')[-16000:], flush=True)
    return run.returncode if before == after else 100


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1]))
