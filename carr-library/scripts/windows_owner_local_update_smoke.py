"""Actual owner-local A-to-B Windows update and recovery acceptance.

A is a real older installation; B is an exact native-free transfer core.
Only this isolated probe creates temporary synthetic TUF keys and a native
Windows vault identity. Native installation, health, backup and restoration
are executed. This does not claim production signing or NVDA acceptance.
"""
from __future__ import annotations

import argparse
from contextlib import nullcontext
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

from carr_library.application import LibraryApp, open_existing_library
from carr_library import installation_lease as leases
from carr_library.audio import runtime as audio_runtime
from carr_library.security import owner_local_updates as owner_updates
from carr_library.audio.capture_types import AudioCleanupPending
from carr_library.library_backup import restore_backup, verify_backup
from carr_library.security._files import TrustError, read_bytes
from carr_library.security.anchors import Anchor, WindowsVaultAnchor
from carr_library.security.installation import UpdateTransaction
from carr_library.security.owner_local_updates import OwnerLocalWindowsBundleAdapter
from carr_library.security.updates import LocalRepositoryClient


HERE = Path(__file__).resolve().parent


def _load(name, path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def probe(installed_a, core_b, source_a, source_b, work, report, *,
          require_audio=False, core_c=None, source_c=None):
    if os.name != 'nt':
        raise RuntimeError('This gate requires real Windows; no substitute skip is accepted.')
    import carr_library
    host = Path(carr_library.__file__).resolve()
    if host.is_relative_to(HERE.parent / 'src') or Path(sys.executable).resolve().is_relative_to(installed_a):
        raise RuntimeError('Use the installed trusted host wheel outside the installation being replaced.')
    if source_a == source_b:
        raise RuntimeError('The update requires distinct exact A and B source commits.')
    if ((core_c is None) != (source_c is None) or
            (core_c is not None and (not require_audio or source_c in (source_a, source_b)))):
        raise RuntimeError('The audio successor requires distinct exact A, B and C source commits.')
    inputs = (installed_a, core_b) + (() if core_c is None else (core_c,))
    for location in (work, report):
        if os.path.lexists(location) or any(location.is_relative_to(root) or root.is_relative_to(location)
                                           for root in inputs):
            raise RuntimeError('Use new, separate work and report folders outside both program bundles.')
    if work.is_relative_to(report) or report.is_relative_to(work):
        raise RuntimeError('The recovery work and public report must be separate.')
    work.mkdir(parents=False)
    report.mkdir(parents=False)
    standard = _load('carr_owner_native_standard', HERE / 'windows_standard_installer_smoke.py')
    managed = _load('carr_owner_native_repository', HERE / 'windows_managed_update_smoke.py')
    producer = _load('carr_owner_native_target',
                     HERE.parent / 'packaging/windows_installer/create_update_target.py')
    maintenance = producer.builder.maintenance
    verifier = maintenance.verifier
    raw_a = read_bytes(installed_a / 'bundle-manifest.json', verifier.MAX_MANIFEST)
    raw_b = read_bytes(core_b / 'bundle-manifest.json', verifier.MAX_MANIFEST)
    manifest_a, manifest_b = json.loads(raw_a), json.loads(raw_b)
    if (manifest_a['source_commit'] != source_a or manifest_b['source_commit'] != source_b
            or manifest_a.get('bundled_native_runtime') is not True
            or manifest_b.get('bundled_native_runtime', False) is not False):
        raise RuntimeError('The supplied native A and native-free B identities differ from this gate.')
    verifier.verify(installed_a, manifest_bytes=raw_a)
    verifier.verify(core_b, manifest_bytes=raw_b)
    if not (installed_a / '.venv/.installation-complete').is_file():
        raise RuntimeError('A must have completed its real offline installation.')
    old_inventory = maintenance.inventory(installed_a)
    target = work / 'signed-target-input'
    target_report = producer.create_update_target(core_b, source_b, target, portable=True)
    if target_report['bundle_manifest_sha256'] != sha256(raw_b).hexdigest():
        raise RuntimeError('The complete target is not the selected unchanged B core.')
    app = LibraryApp(work / 'original synthetic research')
    workspace = app.create_workspace('Owner-local native update')
    imported = app.add_text(workspace, 'Original immutable source',
                           'Original immutable Ukrainian source. Незмінне джерело.')
    if imported.get('state') != 'complete':
        raise RuntimeError('The synthetic research import did not complete.')
    managed._check_source(app, workspace)
    sentinel = app.root / 'retained-owner-project.txt'
    sentinel.write_bytes(b'Independent owner project bytes: retained through every update phase.\n')
    sentinel_raw = sentinel.read_bytes()
    successor = None
    raw_c = None
    if core_c is not None:
        raw_c = read_bytes(core_c / 'bundle-manifest.json', verifier.MAX_MANIFEST)
        manifest_c = json.loads(raw_c)
        if manifest_c['source_commit'] != source_c or manifest_c.get('bundled_native_runtime', False) is not False:
            raise RuntimeError('The distinct C source must be the actual native-free core.')
        verifier.verify(core_c, manifest_bytes=raw_c)
        target_c = work / 'successor-target-input'
        report_c = producer.create_update_target(core_c, source_c, target_c, portable=True)
        if report_c['bundle_manifest_sha256'] != sha256(raw_c).hexdigest():
            raise RuntimeError('The C target changed its original source manifest.')
        successor = (target_c / report_c['target'], report_c, 'owner-successor-C.zip')
    repository = work / 'synthetic signed repository'
    policy = managed._repository(repository, target / target_report['target'], target_report,
        target_name=target_report['target'], product='carr-owner-local-native-probe', successor=successor)
    client = LocalRepositoryClient(work / 'verified target cache', policy)
    reviewed = client.check(repository, target_report['target'])
    package = client.download(repository, target_report['target'], reviewed_sha256=reviewed.sha256)
    token = uuid.uuid4().hex
    profile = 'native-owner-' + token
    anchor = WindowsVaultAnchor('carr/provider/' + profile + '/' + token,
        sha256(str(installed_a).encode('utf-8')).hexdigest(), product=policy.product, profile_id=profile)
    adapter = OwnerLocalWindowsBundleAdapter(verifier.verify, host_bundle=installed_a, timeout=900)
    recovery = work / 'update recovery'

    def transaction():
        # This isolated host has no active application jobs. The owner adapter
        # independently retains the real cross-process maintenance lease.
        return UpdateTransaction(app, installed_a, recovery, policy, anchor, adapter,
            idle_lease=nullcontext)

    audio_snapshot = None
    audio_receipt = installed_a.parent / 'local-install-receipt.json'
    original_receipt = None
    audio_results = []
    if require_audio:
        audio_snapshot = audio_runtime.local_setup_audio_snapshot(installed_a)
        if audio_snapshot is None or audio_snapshot['previous_source_commit'] != source_a:
            raise RuntimeError('This gate requires actual completed A setup with selected pinned audio.')
        original_receipt = read_bytes(audio_receipt, 65536)
        if 'CARR_FFMPEG' in os.environ:
            raise RuntimeError('Automatic audio update qualification cannot use an explicit FFmpeg override.')

    def actual_audio(label, expected_source):
        if not require_audio:
            return
        receipt_sha = sha256(original_receipt).hexdigest()
        output = report / (label + '.wav')
        code = """
import hashlib, json, subprocess, sys, wave
from pathlib import Path
from carr_library.audio.runtime import resolve_ffmpeg, FFMPEG_WINDOWS_SHA256
from carr_library.installation_lease import application_lease
bundle, receipt, output = map(Path, sys.argv[1:4])
source_commit, receipt_sha = sys.argv[4:6]
with application_lease([], prefix=bundle / '.venv'):
    assert hashlib.sha256(receipt.read_bytes()).hexdigest() == receipt_sha
    assert json.loads((bundle / 'bundle-manifest.json').read_bytes())['source_commit'] == source_commit
    binary = resolve_ffmpeg()
    assert binary is not None and binary.resolve(strict=True) == (bundle.parent / 'audio/runtime/ffmpeg.exe').resolve(strict=True)
    with binary.open('rb') as stream:
        assert hashlib.file_digest(stream, 'sha256').hexdigest() == FFMPEG_WINDOWS_SHA256
    subprocess.run([str(binary), '-nostdin', '-hide_banner', '-v', 'error', '-n',
        '-f', 'lavfi', '-i', 'sine=frequency=440:duration=0.1', '-ar', '48000',
        '-ac', '1', '-c:a', 'pcm_s16le', str(output)], check=True, timeout=120)
    with wave.open(str(output), 'rb') as stream:
        assert stream.getframerate() == 48000 and stream.getnchannels() == 1 and stream.getnframes() > 0
    print(json.dumps(dict(status='PASS', source_commit=source_commit,
        original_receipt_sha256=receipt_sha, automatic_audio=True, actual_ffmpeg_render=True)))
"""
        standard.owned_process([installed_a / '.venv/Scripts/python.exe', '-I', '-B', '-X', 'utf8',
            '-c', code, installed_a, audio_receipt, output, expected_source, receipt_sha],
            cwd=work, log=report / (label + '.txt'), timeout=180)
        audio_results.append(dict(stage=label, source_commit=expected_source, status='PASS'))

    def original_data():
        if require_audio:
            if read_bytes(audio_receipt, 65536) != original_receipt:
                raise RuntimeError('The update rewrote the immutable original audio setup receipt.')
            audio_runtime.verify_local_setup_audio_snapshot(installed_a, audio_snapshot)
        managed._check_source(open_existing_library(app.root), workspace)
        if sentinel.read_bytes() != sentinel_raw:
            raise RuntimeError('The update changed unrelated owner project bytes.')

    def exact_a():
        if (read_bytes(installed_a / 'bundle-manifest.json', verifier.MAX_MANIFEST) != raw_a
                or maintenance.inventory(installed_a) != old_inventory or anchor.load().sequence != 1):
            raise RuntimeError('Recovery did not restore every original A program byte and protected state.')
        original_data()
        actual_audio('restored-A-' + str(len(audio_results)), source_a)

    provisioned = finished = False
    try:
        anchor.vault.put(anchor.vault_reference, anchor.vault_binding,
                         anchor.encode(Anchor(1, sha256(raw_a).hexdigest(), int(time.time()))))
        provisioned = True
        tx = transaction()
        actual_audio('initial-A', source_a)
        print('OWNER_UPDATE_STAGE interrupted-old-directory-move', flush=True)

        class SimulatedInterruption(BaseException):
            pass

        write = tx._write

        def interrupt_after_move(record, phase):
            write(record, phase)
            if phase == 'old-moved':
                raise SimulatedInterruption()

        tx._write = interrupt_after_move
        try:
            tx.apply(package)
        except SimulatedInterruption:
            pass
        else:
            raise RuntimeError('The controlled interruption point was not reached.')
        if os.path.lexists(installed_a) or anchor.load().sequence != 1:
            raise RuntimeError('The interrupted move did not retain the expected recoverable A state.')
        tx = transaction()
        if tx.recover() != 'rolled-back':
            raise RuntimeError('Restarted recovery did not restore A after its directory move.')
        exact_a()
        print('OWNER_UPDATE_STAGE interrupted-ready-B-launch-refusal', flush=True)
        actual_health = adapter.health

        def interrupt_after_real_health(*args):
            if not actual_health(*args):
                raise RuntimeError('Actual B failed before the controlled post-install interruption.')
            raise SimulatedInterruption()

        adapter.health = interrupt_after_real_health
        try:
            try:
                tx.apply(package)
            except SimulatedInterruption:
                pass
            else:
                raise RuntimeError('The controlled post-install interruption was not reached.')
        finally:
            adapter.health = actual_health
        if not (installed_a / '.venv/.installation-complete').is_file() or anchor.load().sequence != 1:
            raise RuntimeError('The interrupted ready B did not preserve the uncommitted protected state.')
        blocked_log = report / 'pending-B-launch-refused.txt'
        standard.owned_process([installed_a / '.venv/Scripts/python.exe', '-I', '-B',
            '-m', 'carr_library', '--help'], cwd=work, log=blocked_log, timeout=60, success=False)
        if 'pending maintenance' not in blocked_log.read_text(encoding='utf-8'):
            raise RuntimeError('Ready B failed for a reason other than the pending-maintenance launch guard.')
        tx = transaction()
        if tx.recover() != 'rolled-back':
            raise RuntimeError('Restarted recovery did not restore A from the uncommitted ready B.')
        exact_a()
        print('OWNER_UPDATE_STAGE actual-B-health-then-controlled-refusal', flush=True)
        actual_health = adapter.health

        def reject_after_real_health(*args):
            if not actual_health(*args):
                raise RuntimeError('Actual B failed before the controlled health refusal.')
            return False

        adapter.health = reject_after_real_health
        try:
            try:
                tx.apply(package)
            except TrustError as error:
                if 'failed its health check' not in str(error):
                    raise
            else:
                raise RuntimeError('The controlled health refusal did not trigger rollback.')
        finally:
            adapter.health = actual_health
        exact_a()
        standard.owned_process([installed_a / '.venv/Scripts/python.exe', '-I', '-B',
            '-m', 'carr_library.native_checks', '--bundle-root', installed_a], cwd=work,
            log=report / 'restored-A-native-check.txt', timeout=300)
        print('OWNER_UPDATE_STAGE commit-actual-B', flush=True)
        if require_audio:
            actual_phase = owner_updates.owner_local_phase

            def interrupted_readiness(*args, **kwargs):
                if args[2]['phase'] == 'complete':
                    raise SimulatedInterruption()
                return actual_phase(*args, **kwargs)

            owner_updates.owner_local_phase = interrupted_readiness
            try:
                try:
                    tx.apply(package)
                except SimulatedInterruption:
                    pass
                else:
                    raise RuntimeError('The post-publication readiness interruption was not reached.')
            finally:
                owner_updates.owner_local_phase = actual_phase
            interrupted_record = tx._record()[0]
            proof = leases.owner_local_audio_path(installed_a, interrupted_record['transaction'])
            retained_proof = read_bytes(proof, 8192)
            if anchor.load().sequence != 2 or leases.owner_local_state(installed_a)['state'] != 'pending':
                raise RuntimeError('The interrupted audio publication did not retain committed B and pending readiness.')
            standard.owned_process([installed_a / '.venv/Scripts/python.exe', '-I', '-B',
                '-m', 'carr_library', '--help'], cwd=work,
                log=report / 'audio-pending-B-launch-refused.txt', timeout=60, success=False)
            if 'pending maintenance' not in (report / 'audio-pending-B-launch-refused.txt').read_text(encoding='utf-8'):
                raise RuntimeError('The published proof alone admitted B or failed for an unrelated reason.')
            tx = transaction()
            if tx.recover() != 'complete' or read_bytes(proof, 8192) != retained_proof:
                raise RuntimeError('Audio publication recovery did not retain the exact proof and admit verified B.')
            if tx.recover() != 'complete' or read_bytes(proof, 8192) != retained_proof:
                raise RuntimeError('Terminal audio recovery was not idempotent.')
            accepted = dict(status='complete', previous=str(installed_a.parent / interrupted_record['previous']),
                backup=str(recovery / interrupted_record['backup']),
                backup_sha256=interrupted_record['backup_sha256'])
        else:
            accepted = tx.apply(package)
        if (accepted['status'] != 'complete' or anchor.load().sequence != 2
                or anchor.load().digest != package.release.sha256):
            raise RuntimeError('B did not commit the original authenticated archive identity.')
        previous = Path(accepted['previous'])
        if maintenance.inventory(previous) != old_inventory:
            raise RuntimeError('The complete previous A installation was not retained.')
        record = tx._record()[0]
        raw_installed = read_bytes(installed_a / 'bundle-manifest.json', verifier.MAX_MANIFEST)
        if (record['version'] != 3 or record['core_manifest_sha256'] != sha256(raw_b).hexdigest()
                or record['candidate_manifest_sha256'] != sha256(raw_installed).hexdigest()
                or read_bytes(core_b / 'bundle-manifest.json', verifier.MAX_MANIFEST) != raw_b):
            raise RuntimeError('The durable journal lost the distinct original-core and actual-local identities.')
        verify_backup(Path(accepted['backup']), accepted['backup_sha256'])
        restored = LibraryApp(restore_backup(Path(accepted['backup']), work / 'verified backup restore',
                                             accepted['backup_sha256']))
        managed._check_source(restored, workspace)
        original_data()
        actual_audio('committed-B', source_b)
        python_b = installed_a / '.venv/Scripts/python.exe'
        standard.owned_process([python_b, '-I', '-B', '-m', 'carr_library.native_checks',
            '--bundle-root', installed_a], cwd=work, log=report / 'installed-B-native-check.txt', timeout=300)
        check_data = ("from pathlib import Path; import sys; "
            "from carr_library.application import open_existing_library; "
            "app=open_existing_library(Path(sys.argv[1])); rows=app.search(sys.argv[2], 'immutable'); "
            "assert rows and rows[0].quote == 'immutable'; print('PASS: installed B reads unchanged original research')")
        standard.owned_process([python_b, '-I', '-B', '-c', check_data, app.root, workspace],
            cwd=work, log=report / 'installed-B-original-research.txt', timeout=60)
        print('OWNER_UPDATE_STAGE actual-B-live-application-lease', flush=True)
        ready, release = work / 'held-B-ready', work / 'held-B-release'
        try:
            child = standard.JobProcess([str(python_b), '-I', '-B', '-X', 'utf8', '-c',
                standard.HOLD_APPLICATION, str(ready), str(release)], cwd=work,
                stdin_pipe=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except AudioCleanupPending as error:
            standard.wait_cleanup_owner(error.cleanup_owner)
            raise
        try:
            standard.wait_ready(ready, child)
            try:
                tx.apply(package)
            except RuntimeError as error:
                if 'Close Resonance' not in str(error):
                    raise
            else:
                raise RuntimeError('The installed B process did not exclude an updater before admission.')
            if child.poll() is not None or read_bytes(installed_a / 'bundle-manifest.json', verifier.MAX_MANIFEST) != raw_installed:
                raise RuntimeError('The refused maintenance operation changed or stopped the live application.')
        finally:
            release.write_text('release', encoding='utf-8')
            try:
                child.wait(timeout=10)
            finally:
                standard.stop_owned_process(child)
        if tx.recover() != 'complete':
            raise RuntimeError('The completed protected transaction is not recoverably terminal.')
        original_data()
        successor_result = None
        if successor is not None:
            print('OWNER_UPDATE_STAGE actual-audio-B-to-C-rollback-and-commit', flush=True)
            current_b = maintenance.inventory(installed_a)
            b_anchor = anchor.load()
            b_state = leases.owner_local_state(installed_a)
            first_proof = leases.owner_local_audio_path(installed_a, b_state['transaction'])
            first_proof_raw = read_bytes(first_proof, 8192)
            policy = replace(policy, current_build=2)
            next_client = LocalRepositoryClient(work / 'verified successor cache', policy)
            next_review = next_client.check(repository, successor[2])
            package_c = next_client.download(repository, successor[2],
                reviewed_sha256=next_review.sha256, reviewed_release=next_review)
            tx = transaction()
            adapter.health = reject_after_real_health
            try:
                try:
                    tx.apply(package_c)
                except TrustError as error:
                    if 'failed its health check' not in str(error):
                        raise
                else:
                    raise RuntimeError('The actual C health refusal did not restore B.')
            finally:
                adapter.health = actual_health
            if maintenance.inventory(installed_a) != current_b or anchor.load() != b_anchor:
                raise RuntimeError('The second update failed to restore exact B and its protected state.')
            if tx.recover() != 'rolled-back' or read_bytes(first_proof, 8192) != first_proof_raw:
                raise RuntimeError('The second rollback lost the retained B successor or terminal recovery.')
            actual_audio('second-rollback-B', source_b)
            original_data()
            accepted_c = tx.apply(package_c)
            if (accepted_c['status'] != 'complete' or anchor.load().sequence != 3
                    or anchor.load().digest != package_c.release.sha256):
                raise RuntimeError('The distinct C did not commit its original authenticated target.')
            current_c_raw = read_bytes(installed_a / 'bundle-manifest.json', verifier.MAX_MANIFEST)
            if json.loads(current_c_raw)['source_commit'] != source_c:
                raise RuntimeError('The final installed program does not contain exact C.')
            current_state = leases.owner_local_state(installed_a)
            current_proof = leases.owner_local_audio_path(installed_a, current_state['transaction'])
            current_proof_raw = read_bytes(current_proof, 8192)
            if current_state['schema'] != 2 or read_bytes(first_proof, 8192) != first_proof_raw:
                raise RuntimeError('The second commit did not preserve bounded independent audio successors.')
            if tx.recover() != 'complete' or read_bytes(current_proof, 8192) != current_proof_raw:
                raise RuntimeError('The C terminal audio recovery changed its exact proof.')
            actual_audio('committed-C', source_c)
            original_data()
            verifier.verify(core_c, manifest_bytes=raw_c)
            successor_result = dict(status='PASS', source_c=source_c,
                core_manifest_sha256=sha256(raw_c).hexdigest(),
                installed_manifest_sha256=sha256(current_c_raw).hexdigest(),
                target_sha256=package_c.release.sha256,
                same_synthetic_tuf_root=True, rollback_B='PASS', final_C='PASS',
                retained_B_proof_sha256=sha256(first_proof_raw).hexdigest(),
                current_proof_sha256=sha256(current_proof_raw).hexdigest())
        verifier.verify(core_b, manifest_bytes=raw_b)
        result = dict(schema=1, status='PASS', source_a=source_a, source_b=source_b,
            previous_manifest_sha256=sha256(raw_a).hexdigest(),
            core_manifest_sha256=sha256(raw_b).hexdigest(),
            installed_manifest_sha256=sha256(raw_installed).hexdigest(),
            target_sha256=package.release.sha256, host_package=str(host),
            actual_windows_vault='PASS', actual_offline_B_install='PASS', actual_native_checks='PASS',
            interrupted_move_recovery='PASS', post_actual_health_rollback='PASS',
            interrupted_ready_B_launch_refused='PASS', interrupted_ready_B_recovery='PASS',
            exact_previous_program_retained='PASS', actual_backup_restore='PASS',
            user_source_preserved='PASS', installed_B_live_exclusion='PASS',
            legacy_A_live_exclusion='NOT_CLAIMED', native_in_transfer=False,
            production_publisher='NOT_CONFIGURED', authenticode='NOT_CLAIMED', nvda='NOT_RUN',
            audio_lifecycle='PASS' if require_audio else 'NOT_RUN',
            audio_publication_recovery='PASS' if require_audio else 'NOT_RUN',
            original_audio_receipt_sha256=sha256(original_receipt).hexdigest() if require_audio else None,
            actual_audio_checks=audio_results, audio_second_update=successor_result)
        (report / 'owner-local-update.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n',
                                                      encoding='utf-8')
        finished = True
        return result
    finally:
        if provisioned and finished:
            anchor.vault.delete(anchor.vault_reference, anchor.vault_binding)
        elif provisioned:
            (report / 'retained-native-recovery.json').write_text(json.dumps(dict(
                schema=1, status='ATTENTION', program=str(installed_a), recovery_work=str(recovery),
                reference=anchor.reference, binding=anchor.binding, product=anchor.product,
                profile_id=anchor.profile_id, protected_anchor='RETAINED_FOR_REVIEW'), indent=2) + '\n',
                encoding='utf-8')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('installed-a', 'core-b', 'work', 'report'):
        parser.add_argument('--' + name, required=True, type=Path)
    for name in ('source-a', 'source-b'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--require-audio', action='store_true')
    parser.add_argument('--core-c', type=Path)
    parser.add_argument('--source-c')
    args = parser.parse_args(argv)
    result = probe(args.installed_a.absolute(), args.core_b.absolute(), args.source_a, args.source_b,
                   args.work.absolute(), args.report.absolute(), require_audio=args.require_audio,
                   core_c=args.core_c.absolute() if args.core_c is not None else None, source_c=args.source_c)
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
