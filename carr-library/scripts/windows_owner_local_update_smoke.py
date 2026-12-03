"""Actual owner-local A-to-B Windows update and recovery acceptance.

A is a real older installation; B is an exact native-free transfer core.
Only this isolated probe creates temporary synthetic TUF keys and a native
Windows vault identity. Native installation, health, backup and restoration
are executed. This does not claim production signing or NVDA acceptance.
"""
from __future__ import annotations

import argparse
from contextlib import nullcontext
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

from carr_library.application import LibraryApp, open_existing_library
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


def probe(installed_a, core_b, source_a, source_b, work, report):
    if os.name != 'nt':
        raise RuntimeError('This gate requires real Windows; no substitute skip is accepted.')
    import carr_library
    host = Path(carr_library.__file__).resolve()
    if host.is_relative_to(HERE.parent / 'src') or Path(sys.executable).resolve().is_relative_to(installed_a):
        raise RuntimeError('Use the installed trusted host wheel outside the installation being replaced.')
    if source_a == source_b:
        raise RuntimeError('The update requires distinct exact A and B source commits.')
    for location in (work, report):
        if os.path.lexists(location) or any(location.is_relative_to(root) or root.is_relative_to(location)
                                           for root in (installed_a, core_b)):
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
    repository = work / 'synthetic signed repository'
    policy = managed._repository(repository, target / target_report['target'], target_report,
        target_name=target_report['target'], product='carr-owner-local-native-probe')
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

    def original_data():
        managed._check_source(open_existing_library(app.root), workspace)
        if sentinel.read_bytes() != sentinel_raw:
            raise RuntimeError('The update changed unrelated owner project bytes.')

    def exact_a():
        if (read_bytes(installed_a / 'bundle-manifest.json', verifier.MAX_MANIFEST) != raw_a
                or maintenance.inventory(installed_a) != old_inventory or anchor.load().sequence != 1):
            raise RuntimeError('Recovery did not restore every original A program byte and protected state.')
        original_data()

    provisioned = finished = False
    try:
        anchor.vault.put(anchor.vault_reference, anchor.vault_binding,
                         anchor.encode(Anchor(1, sha256(raw_a).hexdigest(), int(time.time()))))
        provisioned = True
        tx = transaction()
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
            production_publisher='NOT_CONFIGURED', authenticode='NOT_CLAIMED', nvda='NOT_RUN')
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
    args = parser.parse_args(argv)
    result = probe(args.installed_a.absolute(), args.core_b.absolute(), args.source_a, args.source_b,
                   args.work.absolute(), args.report.absolute())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
