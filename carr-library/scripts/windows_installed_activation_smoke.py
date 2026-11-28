"""Real installed Help -> signed download -> Activate and close -> B acceptance.

Run only in an isolated Windows CI account. Synthetic A is built normally from
the selected caller source with only its two version literals changed; B is
the unchanged caller source. Existing immutable-A maintenance acceptance is a
separate gate. No code is injected into either installed application.

The only fixture inputs are a new research library, a fresh signed local TUF
repository, an explicitly provisioned synthetic protected anchor, a reviewed
independent host configuration, and the ordinary saved-library preference.
All GUI actions use real cross-process native keyboard events. No wx object,
dialog method, controller or worker is substituted in the installed program.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from hashlib import sha1, sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
import uuid

from carr_library.application import LibraryApp
from carr_library.library_backup import restore_backup, verify_backup
from carr_library.preferences import preference_file, remember_directory
from carr_library.security._activation_windows import ProcessOwner, application_owners, parent_pid
from carr_library.security._files import json_bytes, json_value, read_bytes
from carr_library.security.anchors import Anchor, WindowsVaultAnchor
from carr_library.security.managed_installation import WindowsManagedSetupAdapter

HERE = Path(__file__).resolve().parent
SOURCE_TEXT = 'Original immutable Ukrainian source. Незмінне джерело Ω.'
CRITERIA = (
    'actual_standard_installation', 'current_source_fixture_derivation',
    'native_update_source_review', 'exact_signed_download',
    'native_activation_consent', 'actual_installed_process_chain',
    'ordinary_app_launcher_exit', 'independent_host_identity',
    'actual_update_commit', 'complete_backup_fresh_restore',
    'previous_application_retained', 'standard_repair_uninstall_original_preserved',
)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def plain(path, *, folder=False):
    path = Path(path).absolute()
    for item in (*reversed(path.parents), path):
        info = item.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise RuntimeError('The acceptance input has a redirected ancestor.')
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) if folder else
            not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
        raise RuntimeError('The acceptance input is not an ordinary exact local file or directory.')
    return path


def digest_file(path):
    path = plain(path)
    before = path.stat()
    with path.open('rb') as stream:
        from hashlib import file_digest
        if (os.fstat(stream.fileno()).st_dev, os.fstat(stream.fileno()).st_ino) != (
                before.st_dev, before.st_ino):
            raise RuntimeError('The acceptance file changed before its complete hash.')
        digest = file_digest(stream, 'sha256').hexdigest()
        held = os.fstat(stream.fileno())
    after = path.stat()
    fields = lambda value: (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)
    if fields(before) != fields(held) or fields(held) != fields(after):
        raise RuntimeError('The acceptance input changed while hashing.')
    return digest


def write_json(path, value):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def git(*args):
    result = subprocess.run(['git', *args], cwd=HERE.parent, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, check=True)
    if len(result.stdout) > 4 * 1024**2 or len(result.stderr) > 128 * 1024:
        raise RuntimeError('The actual Git identity output exceeds its fixed bound.')
    return result.stdout


def source_inventory(expected):
    if not re.fullmatch('[0-9a-f]{40}', expected) or git('rev-parse', 'HEAD').decode().strip() != expected:
        raise RuntimeError('The native host checkout is not the exact selected caller commit.')
    entries = git('ls-tree', '-r', '-z', '--full-tree', expected).split(b'\0')
    result = {}
    for record in entries:
        if not record:
            continue
        metadata, raw_path = record.split(b'\t', 1)
        mode, kind, identity = metadata.decode('ascii').split()
        path = raw_path.decode('utf-8')
        if not path.startswith('carr-library/'):
            continue
        if kind != 'blob' or mode not in ('100644', '100755') or len(result) >= 10000:
            raise RuntimeError('The selected source inventory is not bounded regular Git files.')
        relative = path.removeprefix('carr-library/')
        file = plain(HERE.parent / relative)
        info = file.stat()
        if info.st_size > 64 * 1024**2:
            raise RuntimeError('A native source proof file exceeds its explicit read bound.')
        actual = sha1(('blob ' + str(info.st_size) + '\0').encode())
        with file.open('rb') as stream:
            while block := stream.read(1024 * 1024):
                actual.update(block)
        if actual.hexdigest() != identity:
            raise RuntimeError('A native input differs from the committed source: ' + relative)
        result[relative] = identity
    if not result:
        raise RuntimeError('The complete actual source inventory is empty.')
    return result


def source_copy(app, workspace):
    hits = app.search(workspace, SOURCE_TEXT)
    if len(hits) != 1 or hits[0].quote != SOURCE_TEXT:
        raise RuntimeError('The exact original Unicode source no longer resolves.')
    hit = hits[0]
    if app.copy(workspace, hit.ref, hit.revision, field='quote') != SOURCE_TEXT:
        raise RuntimeError('The public original-bound copy differs after installed activation.')
    closer = getattr(app, 'close_search', None)
    if closer is not None and (not callable(closer) or closer() is not True):
        raise RuntimeError('The actual search owner did not finish cleanup.')


def identity_from_log(path, schema):
    lines = read_bytes(path, 2 * 1024**2).decode('utf-8').splitlines()
    values = [json.loads(line) for line in lines if line.startswith('{') and line.endswith('}')]
    selected = [value for value in values if value.get('schema') == schema]
    if len(selected) != 1:
        raise RuntimeError('The actual external host did not emit one exact identity result.')
    return selected[0]


def probe(args):
    if os.name != 'nt' or not sys.flags.isolated:
        raise RuntimeError('Use an actual isolated Windows host, outside the replaced application.')
    import carr_library
    if 'site-packages' not in Path(carr_library.__file__).resolve().parts:
        raise RuntimeError('The native coordinator must use its actual separately installed wheel.')
    managed = load('carr_installed_activation_managed_fixture', HERE / 'windows_managed_update_smoke.py')
    standard = load('carr_installed_activation_standard_fixture', HERE / 'windows_standard_installer_smoke.py')
    keyboard = load('carr_installed_activation_keyboard', HERE / 'windows_activation_keyboard.py')
    target_builder = load('carr_installed_activation_target_builder',
                          HERE.parent / 'packaging/windows_installer/create_update_target.py')
    maintenance = target_builder.builder.maintenance
    setup_a, evidence_a = plain(args.setup_a), plain(args.build_a)
    prepared_b = plain(args.prepared_b, folder=True)
    record_a = managed._evidence(setup_a, evidence_a, args.source_a)
    fixture = json_value(read_bytes(plain(args.fixture_receipt), 256 * 1024), maximum=256 * 1024)
    if (fixture.get('schema') != 'carr-derived-activation-fixture/1'
            or fixture.get('base_commit') != args.source_b
            or fixture.get('derived_commit') != args.source_a
            or fixture.get('version_before') != '0.2.0.dev3'
            or fixture.get('version_after') != '0.2.0.dev2'
            or sorted(fixture.get('changed_paths', [])) != [
                'carr-library/pyproject.toml', 'carr-library/src/carr_library/__init__.py']):
        raise RuntimeError('The synthetic A receipt must bind exactly the two reviewed version changes.')
    if standard.registry() is not None:
        raise RuntimeError('The account already has a real standard installation; it will be left intact.')
    menu = Path(os.environ['APPDATA']) / 'Microsoft/Windows/Start Menu/Programs/Resonance'
    settings = preference_file()
    if os.path.lexists(menu) or os.path.lexists(settings):
        raise RuntimeError('Use a fresh isolated account without preexisting shortcuts or library preference.')
    work, report = args.work.absolute(), args.report.absolute()
    if work == report or work.is_relative_to(report) or report.is_relative_to(work):
        raise RuntimeError('Use separate authored work and report directories.')
    work.mkdir(parents=False, exist_ok=False)
    report.mkdir(parents=False, exist_ok=False)
    root, recovery = work / 'Installed Resonance Україна Ω', work / 'update recovery'
    target = work / 'prepared target'
    target_report = target_builder.create_update_target(prepared_b, args.source_b, target)
    if (record_a['application_version'] != fixture['version_after']
            or target_report['application_version'] != fixture['version_before']
            or target_report['bundle_manifest_sha256'] == record_a['bundle_manifest_sha256']):
        raise RuntimeError('The real installed A and B versions/source bundles are not distinct and exact.')
    deadline = time.monotonic() + 2400
    def budget(maximum):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('The complete installed activation acceptance deadline expired.')
        return min(maximum, remaining)
    cancelled = lambda: time.monotonic() >= deadline
    checks = {'current_source_fixture_derivation': 'PASS'}
    write_json(report / 'derived-source.json', fixture)
    common = ['/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-']
    print('INSTALLED_ACTIVATION_STAGE normal-setup-A', flush=True)
    standard.owned_process([setup_a, *common, '/DIR=' + str(root),
                            '/LOG=' + str(report / 'install-A.log')],
                           cwd=work, log=report / 'install-A-process.log', timeout=budget(1800))
    standard.inspect_shortcuts(root, report)
    native = WindowsManagedSetupAdapter(maintenance)
    native.verify_current(root)
    old_marker = read_bytes(root / maintenance.MARKER, 8192)
    old_owner = read_bytes(root / maintenance.OWNER, maintenance.MAX_MANIFEST)
    old_inventory = maintenance.inventory(root / 'app')
    checks['actual_standard_installation'] = 'PASS'
    app = LibraryApp(work / 'original synthetic research')
    workspace = app.create_workspace('Installed GUI update acceptance')
    imported = app.add_text(workspace, 'Original immutable source', SOURCE_TEXT)
    if imported.get('state') != 'complete':
        raise RuntimeError('The real initial source import did not complete.')
    source_copy(app, workspace)
    repository = work / 'synthetic signed repository'
    policy = managed._repository(repository, target / target_report['target'], target_report)
    bootstrap = work / 'reviewed publisher root.json'
    bootstrap.write_bytes(policy.bootstrap)
    configuration = work / 'reviewed update source.json'
    configuration.write_bytes(json_bytes(dict(
        schema='carr-update-source/1', product=policy.product, channel=policy.channel,
        current_build=policy.current_build, target='managed-update.zip',
        bootstrap=dict(path=str(bootstrap), sha256=policy.bootstrap_sha256),
        cache=str(work / 'verified target cache'), source=dict(kind='local', path=str(repository)))))
    source_digest, package_digest = digest_file(configuration), target_report['sha256']
    wrapper = HERE.parent / 'packaging/windows_installer/managed_update.py'
    token = uuid.uuid4().hex
    profile = 'native-installed-activation-' + token
    anchor = WindowsVaultAnchor('carr/provider/' + profile + '/' + token,
        sha256(str(root).encode('utf-8')).hexdigest(), product=policy.product, profile_id=profile)
    handoff_parent = work / 'private activation handoffs'
    handoff_parent.mkdir()
    activation_config = work / 'reviewed activation configuration.json'
    host_arguments = [sys.executable, '-I', '-B', '-X', 'utf8', wrapper,
                      '--describe-host', '--program', str(root), '--data', str(app.root),
                      '--recovery', str(recovery)]
    standard.owned_process(host_arguments, cwd=work, log=report / 'host-before.log', timeout=budget(120))
    host_before = identity_from_log(report / 'host-before.log', 'carr-maintenance-host-identity/1')
    if (host_before.get('python_sha256') != digest_file(Path(sys.executable))
            or host_before.get('wrapper_sha256') != digest_file(wrapper)
            or not re.fullmatch('[0-9a-f]{64}', host_before.get('host_sha256', ''))
            or type(host_before.get('package_files')) is not int or host_before['package_files'] <= 0):
        raise RuntimeError('The independently installed host did not prove its actual complete identity.')
    activation_config.write_bytes(json_bytes(dict(
        schema='carr-installed-activation/1',
        python=dict(path=str(Path(sys.executable).absolute()), sha256=host_before['python_sha256']),
        wrapper=dict(path=str(wrapper), sha256=host_before['wrapper_sha256']),
        host_sha256=host_before['host_sha256'],
        source=dict(path=str(configuration), sha256=source_digest), program=str(root),
        recovery=str(recovery), handoff_directory=str(handoff_parent),
        anchor_profile=profile, anchor_reference=anchor.reference)))
    activation_digest = digest_file(activation_config)
    provisioned = finished = False
    preference_digest = None
    child = driver = None
    try:
        anchor.vault.put(anchor.vault_reference, anchor.vault_binding,
                         anchor.encode(Anchor(1, record_a['setup_sha256'], int(time.time()))))
        provisioned = True
        remember_directory(app.root)
        preference_digest = digest_file(settings)
        environment = {key: value for key, value in os.environ.items()
                       if not key.upper().startswith(('PYTHON', 'PIP_'))}
        environment.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                           HF_HUB_DISABLE_TELEMETRY='1', ORT_DISABLE_TELEMETRY='1',
                           PIP_NO_INDEX='1', DO_NOT_TRACK='1')
        print('INSTALLED_ACTIVATION_STAGE actual-native-launcher-and-keyboard', flush=True)
        with (report / 'installed-launcher.log').open('xb') as stream:
            try:
                child = standard.JobProcess([str(root / 'app/ResearchLibrary.exe')], cwd=work,
                    env=environment, stdin_pipe=False, stdout=stream, stderr=stream)
            except standard.AudioCleanupPending as error:
                standard.wait_cleanup_owner(error.cleanup_owner)
                raise
            try:
                driver = keyboard.OwnedKeyboard(child, seconds=budget(1800))
                main = driver.window('Resonance', seconds=120)
                _, app_pid = driver._identity(main)
                with ExitStack() as stack:
                    initial = []
                    selected_pid = app_pid
                    for _ in range(3):
                        item = stack.enter_context(ProcessOwner(selected_pid))
                        initial.append(item.record)
                        if Path(item.record['image']) == root / 'app/ResearchLibrary.exe':
                            break
                        selected_pid = parent_pid(selected_pid)
                    owners = stack.enter_context(application_owners(root, initial))
                    chain = [dict(owner.record) for owner in owners]
                    checks['actual_installed_process_chain'] = 'PASS'
                    write_json(report / 'actual-installed-chain.json', chain)
                    driver.open_update_menu(main)
                    driver.choose_file('Choose the owner-supplied update source configuration', configuration)
                    source_review = driver.window('Review owner update source')
                    driver.contains(source_review, [source_digest, policy.bootstrap_sha256, policy.product])
                    driver.button(source_review, 'Use this source and check signed metadata')
                    checks['native_update_source_review'] = 'PASS'
                    download = driver.window('Review signed update download', seconds=120)
                    driver.contains(download, [package_digest])
                    driver.button(download, 'Download reviewed package')
                    driver.contains(download, ['The exact signed package is prepared.', package_digest])
                    checks['exact_signed_download'] = 'PASS'
                    driver.button(download, 'Review activation and close')
                    driver.choose_file('Choose the owner-supplied activation configuration', activation_config)
                    consent = driver.window('Review activation and close', seconds=120)
                    driver.contains(consent, [activation_digest, source_digest, package_digest,
                                              host_before['host_sha256'], str(app.root)])
                    checkbox = driver.control(consent,
                        'I reviewed this host and package and want to activate after closing')
                    driver.focus_control(consent, checkbox)
                    if driver.message(checkbox, 0x00F0) != 0:  # BM_GETCHECK is read only.
                        raise RuntimeError('The actual activation consent began preselected.')
                    driver.press(consent, 32)
                    driver.wait(lambda: driver.message(checkbox, 0x00F0) == 1,
                                'actual activation checkbox acknowledgement')
                    if not all(owner.alive() for owner in owners) or anchor.load().sequence != 1:
                        raise RuntimeError('The installed application was not retained before final consent.')
                    driver.button(consent, 'Activate and close')
                    checks['native_activation_consent'] = 'PASS'
                    def completed_window():
                        if any(owner.alive() for owner in owners):
                            try:
                                marker = read_bytes(root / maintenance.MARKER, 8192)
                            except OSError:
                                if any(owner.alive() for owner in owners):
                                    raise
                            else:
                                if marker != old_marker and any(owner.alive() for owner in owners):
                                    raise RuntimeError('The installed marker changed before its captured owners exited.')
                        matches = [h for h in driver._enumerate()
                                   if driver.text(h) == 'Resonance update outcome']
                        if len(matches) > 1:
                            raise RuntimeError('The independently owned outcome window is ambiguous.')
                        return matches[0] if matches else None
                    outcome = driver.wait(completed_window, 'actual independent update outcome', seconds=budget(1200))
                    if not all(owner.successful_exit() for owner in owners):
                        raise RuntimeError('Activation finished without successful actual app/redirector/launcher exits.')
                    checks['ordinary_app_launcher_exit'] = 'PASS'
                    driver.foreground(outcome)
                    actual_message = '\n'.join(driver.text(h) for h in driver._enumerate(outcome)
                                               if driver.class_name(h).casefold() == 'static')
                    write_json(report / 'native-outcome.json',
                               dict(caption=driver.text(outcome), message=actual_message))
                    if 'The reviewed update completed.' not in actual_message:
                        raise RuntimeError('The actual independent host reported an incomplete update.')
                    driver.press(outcome, 13)
                    if child.wait(timeout=30) != 0:
                        raise RuntimeError('The real installed launcher did not exit successfully.')
                    standard.wait_owned_tree(child, deadline=time.monotonic() + 30)
            except BaseException:
                if driver is not None:
                    try:
                        write_json(report / 'owned-window-failure.json', driver.snapshot())
                    except BaseException:
                        pass  # Preserve the original native/action failure.
                raise
            finally:
                try:
                    if driver is not None:
                        try:
                            write_json(report / 'native-keyboard-events.json', driver.events)
                        finally:
                            driver.close()
                finally:
                    if child is not None:
                        standard.stop_owned_process(child)
        folders = list(handoff_parent.iterdir())
        if len(folders) != 1:
            raise RuntimeError('The genuine GUI did not create exactly one private handoff.')
        handoff = plain(folders[0], folder=True)
        request_raw = read_bytes(handoff / 'request.json', 16 * 1024)
        request_digest = sha256(request_raw).hexdigest()
        request = json_value(request_raw)
        ready = json_value(read_bytes(handoff / 'ready.json', 16 * 1024))
        accepted_consent = json_value(read_bytes(handoff / 'activate.json', 16 * 1024))
        result = json_value(read_bytes(handoff / 'result.json', 256 * 1024), maximum=256 * 1024)
        if (request.get('schema') != 'carr-activation-handoff/1'
                or request.get('processes') != chain or request.get('configuration_sha256') != activation_digest
                or request.get('configuration') != str(activation_config)
                or request.get('program') != str(root) or request.get('data') != str(app.root)
                or request.get('package_sha256') != package_digest
                or ready != dict(schema='carr-activation-ready/1', request_sha256=request_digest,
                                  nonce=request['nonce'], host_sha256=host_before['host_sha256'])
                or accepted_consent != dict(schema='carr-activation-consent/1',
                                             request_sha256=request_digest, nonce=request['nonce'])
                or result.get('schema') != 'carr-activation-result/1'
                or result.get('request_sha256') != request_digest
                or result.get('host_sha256') != host_before['host_sha256']
                or result.get('application_and_launcher_exited') is not True):
            raise RuntimeError('The actual GUI/request/READY/consent/exit identities do not agree.')
        actual = result['result']
        if (actual.get('status') != 'complete' or actual.get('reviewed_package_sha256') != package_digest
                or actual.get('configuration_sha256') != source_digest
                or actual.get('data_retargeted') is not False or anchor.load().sequence != 2):
            raise RuntimeError('The actual managed transaction did not commit the exact reviewed package.')
        host_proof = identity_from_log(handoff / 'host.log', 'carr-maintenance-host-proof/1')
        if (host_proof.get('source_and_installed_unchanged') is not True
                or host_proof.get('host_sha256') != host_before['host_sha256']
                or host_proof.get('package_files') != host_before['package_files']):
            raise RuntimeError('The independently executing host changed across actual activation.')
        standard.owned_process(host_arguments, cwd=work, log=report / 'host-after.log', timeout=budget(120))
        if identity_from_log(report / 'host-after.log', 'carr-maintenance-host-identity/1') != host_before:
            raise RuntimeError('The complete external host changed after actual activation.')
        if digest_file(configuration) != source_digest or digest_file(activation_config) != activation_digest:
            raise RuntimeError('The exact reviewed source/configuration bytes changed.')
        checks['independent_host_identity'] = checks['actual_update_commit'] = 'PASS'
        previous = Path(actual['previous'])
        if (maintenance.inventory(previous / 'app') != old_inventory
                or read_bytes(previous / maintenance.OWNER, maintenance.MAX_MANIFEST) != old_owner
                or read_bytes(previous / maintenance.MARKER, 8192) != old_marker):
            raise RuntimeError('The real update did not retain the exact complete previous A.')
        checks['previous_application_retained'] = 'PASS'
        verify_backup(Path(actual['backup']), actual['backup_sha256'], cancelled=cancelled)
        restored = LibraryApp(restore_backup(Path(actual['backup']), work / 'verified fresh restore',
                                             actual['backup_sha256'], cancelled=cancelled))
        source_copy(restored, workspace)
        source_copy(app, workspace)
        checks['complete_backup_fresh_restore'] = 'PASS'
        standard.owned_process([root / 'app/ResearchLibrary.exe', '--check-installation'],
            cwd=work, log=report / 'installed-B-native-check.log', timeout=budget(300))
        shortcut_report = report / 'B-shortcuts'
        shortcut_report.mkdir()
        standard.inspect_shortcuts(root, shortcut_report)
        standard.owned_process([root / 'maintenance/ResonanceSetup.exe', *common,
            '/LOG=' + str(report / 'repair-B.log')], cwd=work,
            log=report / 'repair-B-process.log', timeout=budget(1800))
        source_copy(app, workspace)
        standard.owned_process([root / 'unins000.exe', *common,
            '/LOG=' + str(report / 'uninstall-B.log')], cwd=work,
            log=report / 'uninstall-B-process.log', timeout=budget(900))
        if ((root / 'app').exists() or standard.registry() is not None
                or any((menu / name).exists() for name in
                       ('Resonance.lnk', 'Repair Resonance.lnk', 'Uninstall Resonance.lnk'))
                or not previous.is_dir()):
            raise RuntimeError('Actual standard cleanup or retained recovery is incomplete.')
        source_copy(app, workspace)
        checks['standard_repair_uninstall_original_preserved'] = 'PASS'
        if set(checks) != set(CRITERIA) or any(value != 'PASS' for value in checks.values()):
            raise RuntimeError('The exact installed activation business criteria are incomplete.')
        write_json(report / 'actual-handoff.json', dict(request=request, ready=ready,
            consent=accepted_consent, result=result, host_proof=host_proof))
        finished = True
        return dict(schema='carr-installed-gui-activation/1', status='PASS',
            source_a=args.source_a, source_b=args.source_b, criteria=checks, checks=len(checks),
            source_fixture='EXACT_CURRENT_CALLER_PLUS_TWO_VERSION_LITERALS',
            normal_installed_activation_ui='PASS',
            activation_entry_scope='INSTALLED_GUI_CONFIGURED_INDEPENDENT_HOST',
            input_protocol='REAL_JOB_BOUND_USER32_KEYBOARD',
            native_keyboard_events=len(driver.events), actual_process_chain=chain,
            actual_signed_target_sha256=package_digest, host_identity_sha256=host_before['host_sha256'],
            protected_anchor_sequence=2, no_application_injection=True,
            default_publisher='NOT_CONFIGURED', authenticode='NOT_CLAIMED', nvda='NOT_RUN')
    finally:
        if provisioned and finished:
            anchor.vault.delete(anchor.vault_reference, anchor.vault_binding)
        elif provisioned:
            write_json(report / 'retained-native-recovery.json', dict(
                schema=1, status='ATTENTION', program=str(root), recovery=str(recovery),
                reference=anchor.reference, profile_id=profile, protected_anchor='RETAINED_FOR_REVIEW'))
        if preference_digest is not None:
            if digest_file(settings) != preference_digest:
                raise RuntimeError('The authored library preference changed; it has been retained for review.')
            settings.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('setup-a', 'build-a', 'prepared-b', 'fixture-receipt', 'work', 'report'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--source-a', required=True)
    parser.add_argument('--source-b', required=True)
    args = parser.parse_args(argv)
    before = source_inventory(args.source_b)
    result = None
    error = None
    try:
        result = probe(args)
    except BaseException as caught:
        error = caught
    try:
        after = source_inventory(args.source_b)
        if after != before:
            raise RuntimeError('The complete committed native source changed during acceptance.')
        proof = dict(schema='carr-native-source-proof/1', source=args.source_b,
                     files=len(before), sha256=sha256(json_bytes(before)).hexdigest(),
                     before_after_unchanged=True)
        if args.report.is_dir():
            write_json(args.report / 'complete-source-proof.json', proof)
    except BaseException as identity_error:
        if error is not None:
            print('Additional native source proof failure: ' + str(identity_error), file=sys.stderr)
        else:
            error = identity_error
    if error is not None:
        raise error
    result['complete_source_identity'] = proof
    write_json(args.report / 'installed-gui-activation.json', result)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
