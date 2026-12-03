"""Signing admission tests with explicit, non-executable public fixtures.

No key is generated and no certificate/Authenticode success is claimed here.
The process adapter in these source tests is synthetic; release acceptance
requires the existing native Windows lifecycle with actual publisher inputs.
"""
from contextlib import contextmanager
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from types import SimpleNamespace

import pytest

from carr_library.security._files import TrustError
from carr_library.security.managed_installation import validate_setup_receipt

from tests.packaging.test_standard_installer import payload, build, probe as native
from tests.packaging.test_assemble_owner_delivery import complete, owner, publish


ROOT = Path(__file__).resolve().parents[2]
signing = build.authenticode


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode('utf-8')


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture
def public_profile(tmp_path):
    tool = tmp_path / 'synthetic SDK SignTool $fixture.exe'
    tool.write_bytes(b'PUBLIC NON-EXECUTABLE SDK FIXTURE; never launched')
    value = dict(schema=1, signtool=str(tool), signtool_sha256=digest(tool.read_bytes()),
                 certificate_sha1='1' * 40, certificate_store='CurrentUser',
                 timestamp_url='https://timestamp.example.invalid/rfc3161')
    path = tmp_path / 'public-signing-profile.json'
    path.write_bytes(encoded(value))
    return SimpleNamespace(path=path, value=value, tool=tool)


def signature(raw, *, certificate='2' * 64):
    return dict(status='Valid', signature_type='Authenticode', certificate_sha1='1' * 40,
                certificate_sha256=certificate, publisher_subject='CN=PUBLIC SOURCE TEST FIXTURE',
                timestamp_certificate_sha1='3' * 40, timestamp_certificate_sha256='4' * 64,
                timestamp_subject='CN=PUBLIC TIMESTAMP FIXTURE', sha256=digest(raw), bytes=len(raw))


def native_fields(value):
    return {key: item for key, item in value.items() if key not in ('sha256', 'bytes')}


@pytest.fixture
def prepared(tmp_path, payload, public_profile, monkeypatch):
    # This fixture exercises compilation admission, not a real signed launcher.
    monkeypatch.setattr(build, '_verify_signed_launcher', lambda *args: None)
    output = tmp_path / 'signed source fixture'
    build.prepare(payload[0], output, manifest_sha256=payload[1],
                  signing_profile=public_profile.path)
    compiler = tmp_path / 'synthetic ISCC.exe'
    compiler.write_bytes(b'NON-EXECUTABLE COMPILER FIXTURE')
    lock = json.loads((ROOT / 'packaging/windows_installer/toolchain.lock.json').read_bytes())
    toolchain = dict(schema=1, version=lock['version'], archive_sha256=lock['sha256'],
                     iscc_sha256=digest(compiler.read_bytes()))
    receipt = tmp_path / 'compiler-receipt.json'
    receipt.write_bytes(encoded(toolchain))
    return SimpleNamespace(output=output, compiler=compiler, receipt=receipt,
                           toolchain=toolchain, profile=public_profile)


def simulated_compile(monkeypatch, prepared, *, failure=None):
    """Only the process/OS seams are simulated; file/receipt guards stay real."""
    calls = []
    binary = b'PUBLIC SYNTHETIC FINAL SIGNED BYTES; no native signature'
    expected = signature(binary)

    def command(arguments, **kwargs):
        calls.append((list(arguments), kwargs))
        assert kwargs['timeout'] in (120, 900)
        assert kwargs.get('shell', False) is False
        if arguments[0] == str(prepared.compiler):
            assert arguments[-1] == str(prepared.output / 'ResonanceSetup.iss')
            assert any(arg.startswith('/S' + signing.SIGN_NAME + '=') for arg in arguments)
            assert any(arg.startswith('/S' + signing.VERIFY_NAME + '=') for arg in arguments)
            assert not any(arg.lower() in ('/ni', '/ns', '--no-signing') for arg in arguments)
            if failure == 'compiler':
                raise subprocess.CalledProcessError(2, arguments)
            (prepared.output / 'compiled').mkdir()
            (prepared.output / 'compiled/ResonanceSetup.exe').write_bytes(binary)
        else:
            assert arguments == [str(prepared.profile.tool), 'verify', '/pa', '/all', '/tw',
                                 str(prepared.output / 'compiled/ResonanceSetup.exe')]
            if failure == 'verify-warning':
                raise subprocess.CalledProcessError(2, arguments)
        return SimpleNamespace(returncode=0)

    value = native_fields(expected)
    if failure == 'wrong-certificate':
        value['certificate_sha1'] = '9' * 40
    elif failure == 'missing-timestamp':
        value['timestamp_certificate_sha1'] = None
    elif failure == 'catalog':
        value['signature_type'] = 'Catalog'
    monkeypatch.setattr(build, 'os', SimpleNamespace(name='nt', path=os.path))
    monkeypatch.setattr(signing, '_windows', lambda: None)
    monkeypatch.setattr(signing, 'run_owned', command)
    monkeypatch.setattr(signing, '_native_signature', lambda path: copy.deepcopy(value))
    return calls, binary, expected


def compile_fixture(prepared):
    return build.compile_setup(prepared.output, iscc=prepared.compiler,
                               toolchain_receipt=prepared.receipt)


@pytest.mark.parametrize('field,value', [
    ('private_key', 'UNACCEPTED'), ('password', 'UNACCEPTED'), ('command', 'UNACCEPTED'),
    ('schema', True), ('certificate_sha1', '0' * 39), ('certificate_sha1', ['1' * 40]),
    ('certificate_store', 'Root'), ('signtool_sha256', 'G' * 64),
    ('signtool', 'signtool.exe'), ('signtool', '//server/share/signtool.exe'),
    ('timestamp_url', 'https://user:secret@example.invalid/time'),
    ('timestamp_url', 'https://example.invalid/time?token=UNACCEPTED'),
    ('timestamp_url', 'https://example.invalid/time#fragment'),
    ('timestamp_url', 'file:///tmp/timestamp'), ('timestamp_url', 'https://example.invalid/\ncommand'),
    ('timestamp_url', 'https://example.invalid:999999/time'),
])
def test_public_profile_rejects_authority_guessing_secrets_and_command_inputs(public_profile, field, value):
    candidate = dict(public_profile.value, **{field: value})
    with pytest.raises(ValueError):
        signing.validate_profile(candidate)


def test_duplicate_profile_fields_refused_before_any_output(tmp_path, payload, public_profile):
    public_profile.path.write_bytes(b'{"schema":1,"schema":1}')
    output = tmp_path / 'must not exist'
    with pytest.raises(ValueError, match='Duplicate'):
        build.prepare(payload[0], output, manifest_sha256=payload[1],
                      signing_profile=public_profile.path)
    assert not output.exists()


def test_wrong_selected_sdk_bytes_refused_before_output(tmp_path, payload, public_profile):
    public_profile.tool.write_bytes(b'different untrusted tool')
    output = tmp_path / 'must not exist'
    with pytest.raises(ValueError, match='reviewed SHA-256'):
        build.prepare(payload[0], output, manifest_sha256=payload[1],
                      signing_profile=public_profile.path)
    assert not output.exists()


def test_linked_profile_and_tool_are_not_admitted(tmp_path, payload, public_profile):
    alias = tmp_path / 'second-link.exe'
    os.link(public_profile.tool, alias)
    with pytest.raises(ValueError, match='plain, unlinked'):
        build.prepare(payload[0], tmp_path / 'no output', manifest_sha256=payload[1],
                      signing_profile=public_profile.path)
    assert not (tmp_path / 'no output').exists()
    alias.unlink()
    os.link(public_profile.path, tmp_path / 'second-profile.json')
    with pytest.raises(ValueError, match='plain, unlinked'):
        signing.load_profile(public_profile.path)


@pytest.mark.parametrize('store', ['CurrentUser', 'LocalMachine'])
def test_inno_commands_pin_certificate_algorithms_timestamp_and_warning_policy(public_profile, store):
    profile = dict(public_profile.value, certificate_store=store)
    sign, verify = signing.compiler_arguments(profile)
    assert '/sha1 ' + profile['certificate_sha1'] in sign
    assert '/fd SHA256' in sign and '/td SHA256' in sign
    assert '/tr ' + profile['timestamp_url'] in sign
    assert '/s My' in sign and ('/sm' in sign) == (store == 'LocalMachine')
    assert '$$fixture.exe' in sign and sign.endswith(' $f')
    assert verify.endswith(' verify /pa /all /tw $f')
    assert '/a ' not in sign and '/p ' not in sign and '/f ' not in sign

    # Inno 6.7.4 Shared.CommonFunc.GetParamStr toggles every quote; unlike
    # the C argv dialect, a preceding backslash does not escape it.
    outer = subprocess.list2cmdline([sign, verify])
    parsed = [word.replace('"', '')
              for word in re.findall(r'(?:[^\s"]|"[^"]*")+', outer)]
    assert parsed == [sign, verify]
    assert all('"' not in value and '$q' in value for value in parsed)

    # The compiler then expands $q/$$/$f once, after parsing /S. Literal
    # dollar-prefixed filenames must survive without becoming placeholders.
    target = str(public_profile.tool.parent / 'fresh setup with spaces.exe')
    substitutions = {'$': '$', 'q': '"', 'f': subprocess.list2cmdline([target])}
    for value in parsed:
        command = value.split('=', 1)[1]
        expanded = re.sub(r'\$([$qf])',
                          lambda match: substitutions[match.group(1)], command)
        assert expanded.startswith(subprocess.list2cmdline([profile['signtool']]) + ' ')
        assert expanded.endswith(' ' + subprocess.list2cmdline([target]))


def test_unsigned_mode_retains_diagnostic_contract(tmp_path, payload):
    output = tmp_path / 'unsigned source'
    record = build.prepare(payload[0], output, manifest_sha256=payload[1])
    assert record['schema'] == 1 and record['release_status'] == 'unsigned-private-candidate'
    assert record['authenticode_verified'] is False and 'authenticode' not in record
    assert not (output / 'signing-profile.json').exists()
    assert not (output / 'signed-uninstallers').exists()
    text = (output / 'ResonanceSetup.iss').read_text(encoding='utf-8-sig')
    assert 'SignTool=' not in text and 'SignedUninstaller=' not in text


def test_signed_source_preparation_never_claims_native_verification(prepared):
    record = json.loads((prepared.output / 'setup-build.json').read_bytes())
    text = (prepared.output / 'ResonanceSetup.iss').read_text(encoding='utf-8-sig')
    assert record['schema'] == 2 and record['status'] == 'SOURCE_PREPARED'
    assert record['release_status'] == 'authenticode-pending'
    assert record['authenticode_verified'] is False and record['windows_installation_verified'] is False
    assert record['authenticode']['setup'] is None
    assert record['authenticode']['uninstaller_signing'] == 'NOT_RUN'
    assert text.count('SignTool=') == 2 and 'SignedUninstaller=yes' in text
    assert text.index('SignTool=' + signing.SIGN_NAME) < text.index('SignTool=' + signing.VERIFY_NAME)
    assert text.index('SignedUninstaller=yes') < text.index('[Dirs]')
    assert 'signtool' not in record['authenticode']['profile']
    assert list((prepared.output / 'signed-uninstallers').iterdir()) == []


def test_verified_final_byte_receipt_uses_actual_final_size_and_digest(monkeypatch, prepared):
    calls, raw, expected = simulated_compile(monkeypatch, prepared)
    record = compile_fixture(prepared)
    assert len(calls) == 2
    assert record['schema'] == 2 and record['status'] == 'BUILT_NOT_INSTALLED'
    assert record['release_status'] == 'authenticode-verified-candidate'
    assert record['authenticode_verified'] is True
    assert record['windows_installation_verified'] is False and record['nvda_verified'] is False
    assert record['setup_sha256'] == digest(raw) and record['setup_bytes'] == len(raw)
    assert record['authenticode']['setup'] == expected
    assert record['authenticode']['uninstaller_signing'] == 'INNO_SIGN_AND_VERIFY'
    assert json.loads((prepared.output / 'setup-build.json').read_bytes()) == record
    admitted = validate_setup_receipt(prepared.output / 'compiled/ResonanceSetup.exe',
                                     encoded(record), source_commit=record['source_commit'],
                                     version=record['application_version'])
    assert admitted == record


@pytest.mark.parametrize('failure', [
    'compiler', 'verify-warning', 'wrong-certificate', 'missing-timestamp', 'catalog'])
def test_failed_or_warning_native_verification_never_promotes_pending_receipt(monkeypatch, prepared, failure):
    simulated_compile(monkeypatch, prepared, failure=failure)
    before = (prepared.output / 'setup-build.json').read_bytes()
    with pytest.raises((ValueError, subprocess.CalledProcessError)):
        compile_fixture(prepared)
    assert (prepared.output / 'setup-build.json').read_bytes() == before
    assert json.loads(before)['authenticode_verified'] is False


@pytest.mark.parametrize('changed', ['tool', 'profile', 'template', 'cached-uninstaller', 'compiled'])
def test_changed_or_reused_signing_inputs_refuse_before_compiler(monkeypatch, prepared, changed):
    if changed == 'tool':
        prepared.profile.tool.write_bytes(b'changed SDK tool')
    elif changed == 'profile':
        profile = dict(prepared.profile.value, certificate_sha1='9' * 40)
        (prepared.output / 'signing-profile.json').write_bytes(encoded(profile))
    elif changed == 'template':
        with (prepared.output / 'ResonanceSetup.iss').open('ab') as stream:
            stream.write(b'\n; changed after admission')
    elif changed == 'cached-uninstaller':
        (prepared.output / 'signed-uninstallers/foreign.exe').write_bytes(b'never reused')
    else:
        (prepared.output / 'compiled').mkdir()
        (prepared.output / 'compiled/foreign.exe').write_bytes(b'never overwritten')
    monkeypatch.setattr(build, 'os', SimpleNamespace(name='nt', path=os.path))
    monkeypatch.setattr(build.subprocess, 'run', lambda *a, **k: pytest.fail('unadmitted compiler executed'))
    monkeypatch.setattr(signing, 'run_owned', lambda *a, **k: pytest.fail('unadmitted signer executed'))
    with pytest.raises(ValueError):
        compile_fixture(prepared)
    assert json.loads((prepared.output / 'setup-build.json').read_bytes())['authenticode_verified'] is False


@pytest.mark.parametrize('field,value', [
    ('status', 'NotTrusted'), ('status', 'HashMismatch'), ('signature_type', 'Catalog'),
    ('certificate_sha1', '9' * 40), ('timestamp_certificate_sha1', None),
    ('timestamp_certificate_sha256', 'bad'), ('publisher_subject', ''),
    ('timestamp_subject', 'embedded\ncontrol'),
])
def test_signature_fields_reject_untrusted_wrong_publisher_and_missing_timestamp(public_profile, field, value):
    report = signature(b'fixture')
    report[field] = value
    with pytest.raises(ValueError):
        signing.validate_signature(native_fields(report), public_profile.value,
                                   checksum=report['sha256'], size=report['bytes'])


def test_source_host_cannot_claim_native_authenticode(monkeypatch, public_profile, tmp_path):
    monkeypatch.setattr(signing, 'os', SimpleNamespace(name='posix'))
    with pytest.raises(RuntimeError, match='native Windows'):
        signing.verify(tmp_path / 'absent.exe', public_profile.value)


@pytest.fixture
def signed_complete(complete, public_profile):
    # A data-only, explicitly synthetic signed-receipt fixture. The target's
    # actual native verifier is replaced only in tests that exercise that seam.
    record = complete.receipt
    expected = signature(complete.binary)
    record.update(schema=2, release_status='authenticode-verified-candidate',
                  authenticode_verified=True,
                  authenticode=dict(schema=1, profile=signing.public_profile(public_profile.value),
                                    setup=expected, uninstaller_signing='INNO_SIGN_AND_VERIFY'))
    (complete.prepared / 'setup-build.json').write_bytes(encoded(record))
    (complete.prepared / 'signing-profile.json').write_bytes(encoded(public_profile.value))
    complete.result.update(release_status=record['release_status'], authenticode_verified=True,
        authenticode=dict(profile=record['authenticode']['profile'], setup=expected,
                          cached_setup=expected, installed_uninstaller=signature(b'fixture uninstaller'),
                          repaired_uninstaller=signature(b'fixture repaired uninstaller'),
                          installed_launcher=signature(b'fixture source-bound launcher'),
                          repaired_launcher=signature(b'fixture source-bound launcher')))
    complete.qualification.write_bytes(encoded(complete.result))
    complete.profile = public_profile
    return complete


@pytest.mark.parametrize('change', [
    'schema', 'unsigned-flag', 'missing-evidence', 'wrong-size', 'wrong-file-hash',
    'wrong-cert', 'no-timestamp', 'extra-key', 'uninstaller-not-run'])
def test_data_only_signed_receipts_cannot_substitute_inconsistent_evidence(signed_complete, change):
    record = copy.deepcopy(signed_complete.receipt)
    if change == 'schema':
        record['schema'] = True
    elif change == 'unsigned-flag':
        record['authenticode_verified'] = False
    elif change == 'missing-evidence':
        del record['authenticode']
    elif change == 'wrong-size':
        record['authenticode']['setup']['bytes'] += 1
    elif change == 'wrong-file-hash':
        record['authenticode']['setup']['sha256'] = '9' * 64
    elif change == 'wrong-cert':
        record['authenticode']['profile']['certificate_sha1'] = '9' * 40
    elif change == 'no-timestamp':
        record['authenticode']['setup']['timestamp_certificate_sha1'] = None
    elif change == 'extra-key':
        record['authenticode']['private_key'] = 'never admitted'
    else:
        record['authenticode']['uninstaller_signing'] = 'NOT_RUN'
    with pytest.raises(TrustError):
        validate_setup_receipt(signed_complete.prepared / 'compiled/ResonanceSetup.exe',
                               encoded(record), source_commit=signed_complete.commit, version='3.0.0')


def test_signature_receipt_does_not_accept_changed_executable_bytes(signed_complete):
    executable = signed_complete.prepared / 'compiled/ResonanceSetup.exe'
    executable.write_bytes(b'changed after signature')
    with pytest.raises(TrustError):
        validate_setup_receipt(executable, encoded(signed_complete.receipt),
                               source_commit=signed_complete.commit, version='3.0.0')


def test_target_requires_fresh_native_verification_even_with_positive_receipt(monkeypatch, signed_complete, tmp_path):
    target = build.load('signed_target_refusal_test', ROOT / 'packaging/windows_installer/create_update_target.py')
    calls = []
    def refuse(path, record, profile):
        calls.append(path)
        raise ValueError('explicit synthetic native failure')
    monkeypatch.setattr(target.builder.authenticode, 'require_receipt_signature', refuse)
    output = tmp_path / 'no published signed target'
    with pytest.raises(ValueError, match='synthetic native failure'):
        target.create_update_target(signed_complete.prepared, signed_complete.commit, output)
    assert calls == [signed_complete.prepared / 'compiled/ResonanceSetup.exe']
    assert not output.exists()


def test_authenticode_does_not_provision_tuf_publisher(monkeypatch, signed_complete, tmp_path):
    target = build.load('signed_target_boundary_test', ROOT / 'packaging/windows_installer/create_update_target.py')
    calls = []
    def verify(path, record, profile):
        assert record['setup_sha256'] == digest(path.read_bytes())
        calls.append(path)
        return record['authenticode']['setup']
    monkeypatch.setattr(target.builder.authenticode, 'require_receipt_signature', verify)
    result = target.create_update_target(signed_complete.prepared, signed_complete.commit,
                                        tmp_path / 'synthetic signed-setup target')
    assert len(calls) >= 2
    assert result['kind'] == 'unsigned-managed-update-target'
    assert result['publisher_authority'] == 'NOT_PROVISIONED'
    assert result['setup_release_status'] == 'authenticode-verified-candidate'
    assert result['setup_authenticode_verified'] is True
    assert result['native_update'] == 'NOT_RUN'


@pytest.mark.parametrize('state', ['missing', 'wrong-publisher', 'wrong-repair', 'no-timestamp',
                                  'missing-gate', 'missing-launcher', 'changed-launcher'])
def test_signed_owner_delivery_requires_real_lifecycle_and_uninstaller_states(signed_complete, state):
    result = copy.deepcopy(signed_complete.result)
    if state == 'missing':
        del result['authenticode']['installed_uninstaller']
    elif state == 'wrong-publisher':
        result['authenticode']['installed_uninstaller']['certificate_sha256'] = '9' * 64
    elif state == 'wrong-repair':
        result['authenticode']['cached_setup'] = signature(b'different cached setup')
    elif state == 'no-timestamp':
        result['authenticode']['repaired_uninstaller']['timestamp_certificate_sha1'] = None
    elif state == 'missing-launcher':
        del result['authenticode']['installed_launcher']
    elif state == 'changed-launcher':
        result['authenticode']['repaired_launcher'] = signature(b'another signed launcher')
    else:
        result['actual_uninstall'] = False
    with pytest.raises(ValueError):
        owner._standard_qualification(result, signed_complete.receipt, signed_complete.commit,
                                      signed_complete.receipt['bundle_manifest_sha256'])
    assert not signed_complete.output.exists()


def test_signed_owner_evidence_keeps_all_existing_scope_limits(signed_complete):
    owner._standard_qualification(signed_complete.result, signed_complete.receipt,
                                  signed_complete.commit, signed_complete.receipt['bundle_manifest_sha256'])
    assert signed_complete.result['nvda_verified'] is False
    assert signed_complete.result['native_network_trace'] == 'NOT_RUN'


@pytest.mark.parametrize('supplied', [False, True])
def test_signed_native_gate_refuses_missing_or_mismatched_profile_before_work(
        monkeypatch, signed_complete, tmp_path, supplied):
    monkeypatch.setattr(native, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(native, '_probe', lambda *a, **k: pytest.fail('native lifecycle started'))
    path = None
    if supplied:
        path = signed_complete.profile.path
        changed = dict(signed_complete.profile.value, certificate_sha1='9' * 40)
        path.write_bytes(encoded(changed))
        monkeypatch.setattr(native, 'signature_support', lambda: signing)
    work, report = tmp_path / 'native-work', tmp_path / 'native-report'
    with pytest.raises(ValueError, match='publisher profile'):
        native.probe(signed_complete.prepared / 'compiled/ResonanceSetup.exe',
                     signed_complete.prepared / 'setup-build.json', work, report, signing_profile=path)
    assert not work.exists() and not report.exists()


def test_native_signature_ownership_survives_lifecycle_and_failure(monkeypatch, signed_complete, tmp_path):
    monkeypatch.setattr(native, 'os', SimpleNamespace(name='nt'))
    events = []
    @contextmanager
    def held(path, profile):
        events.append('held')
        try:
            yield signed_complete.receipt['authenticode']['setup']
        finally:
            events.append('released')
    def lifecycle(*args, **kwargs):
        assert events == ['held']
        assert kwargs['signature_context'][2] == signed_complete.receipt['authenticode']['setup']
        events.append('lifecycle')
        raise RuntimeError('explicit cleanup-completed fixture failure')
    monkeypatch.setattr(signing, 'verified_signature', held)
    monkeypatch.setattr(native, 'signature_support', lambda: signing)
    monkeypatch.setattr(native, '_probe', lifecycle)
    with pytest.raises(RuntimeError, match='cleanup-completed'):
        native.probe(signed_complete.prepared / 'compiled/ResonanceSetup.exe',
                     signed_complete.prepared / 'setup-build.json', tmp_path / 'work', tmp_path / 'report',
                     signing_profile=signed_complete.profile.path)
    assert events == ['held', 'lifecycle', 'released']


def test_native_installed_and_repaired_checks_use_actual_paths_and_certificate(monkeypatch, public_profile, tmp_path):
    original, uninstaller = signature(b'original signed setup'), signature(b'actual uninstaller fixture')
    launcher = signature(b'exact signed launch-entry fixture')
    (tmp_path / 'app').mkdir()
    (tmp_path / 'app/native-launcher-build.json').write_bytes(encoded(dict(
        schema=2, release_status='authenticode-verified-candidate',
        authenticode=dict(schema=1, profile=signing.public_profile(public_profile.value), launcher=launcher))))
    calls = []
    def verify(path, profile):
        calls.append(path)
        return {'ResonanceSetup.exe': original, 'unins000.exe': uninstaller,
                'ResearchLibrary.exe': launcher}[path.name]
    monkeypatch.setattr(signing, 'verify', verify)
    context = signing, public_profile.value, original
    assert native._installed_signatures(tmp_path, context) == (original, uninstaller, launcher)
    assert calls == [tmp_path / 'maintenance/ResonanceSetup.exe', tmp_path / 'unins000.exe',
                     tmp_path / 'app/ResearchLibrary.exe']
    uninstaller['certificate_sha256'] = '9' * 64
    with pytest.raises(RuntimeError, match='different publisher'):
        native._installed_signatures(tmp_path, context)
    uninstaller['certificate_sha256'] = original['certificate_sha256']
    launcher['sha256'] = '8' * 64
    with pytest.raises(RuntimeError, match='launch entry'):
        native._installed_signatures(tmp_path, context)


def test_windows_signature_query_does_not_inherit_pwsh_modules(monkeypatch, public_profile, tmp_path):
    path = tmp_path / "signed path ' $literal.exe"
    calls = []
    monkeypatch.setenv('PSModulePath', 'UNTRUSTED POWERSHELL 7 MODULE PATH')
    monkeypatch.setenv('PsMoDuLePaTh', 'SECOND CASE VARIANT')
    monkeypatch.setattr(signing, '_system_powershell', lambda: public_profile.tool)
    expected = native_fields(signature(b'fixture'))
    def run(arguments, **kwargs):
        calls.append((arguments, kwargs))
        return SimpleNamespace(stdout=json.dumps(expected), returncode=0)
    monkeypatch.setattr(signing, 'run_owned', run)
    assert signing._native_signature(path) == expected
    command, options = calls[0]
    assert command[0] == str(public_profile.tool)
    assert '-NoProfile' in command and '-NonInteractive' in command
    assert str(path) not in command[-1]
    assert options['env']['CARR_RELEASE_SIGNED_FILE'] == str(path)
    assert not any(name.upper() == 'PSMODULEPATH' for name in options['env'])
    assert r"Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Security" in command[-1]
    assert r"Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Utility" in command[-1]
    assert 'Microsoft.PowerShell.Security\\Get-AuthenticodeSignature -LiteralPath' in command[-1]
    assert 'Microsoft.PowerShell.Utility\\ConvertTo-Json' in command[-1]
    assert options['capture'] is True and options['timeout'] == 120
    assert options['max_output'] == 16 * 1024



@pytest.mark.parametrize('receipt_state', ['unsigned', 'other-publisher'])
def test_signed_setup_reuses_exact_launcher_admission_before_output(
        monkeypatch, tmp_path, payload, public_profile, receipt_state):
    calls = []
    receipt = dict(schema=2, release_status='authenticode-verified-candidate',
                   authenticode=dict(profile=signing.public_profile(public_profile.value)))
    if receipt_state == 'unsigned':
        receipt.update(schema=1, release_status='unsigned-private-candidate')
    else:
        receipt['authenticode']['profile']['certificate_sha1'] = '9' * 40
    def admit(directory, source_commit, *, receipt_name, launcher_signing_profile):
        calls.append((directory, source_commit, receipt_name, launcher_signing_profile))
        return b'explicit synthetic admitted bytes', encoded(receipt)
    original_load = build.load
    def loader(name, path):
        if Path(path).name == 'build_windows_bundle.py':
            return SimpleNamespace(verify_native_launcher=admit)
        return original_load(name, path)
    monkeypatch.setattr(build, 'load', loader)
    output = tmp_path / 'no signed setup'
    with pytest.raises(ValueError, match='selected publisher'):
        build.prepare(payload[0], output, manifest_sha256=payload[1],
                      signing_profile=public_profile.path)
    assert len(calls) == 1
    assert calls[0][0] == payload[0]
    assert calls[0][1] == json.loads((payload[0] / 'bundle-manifest.json').read_bytes())['source_commit']
    assert calls[0][2:] == ('native-launcher-build.json', public_profile.path)
    assert not output.exists()


def test_direct_sign_requires_exact_unsigned_input_before_invoking_tool(
        monkeypatch, public_profile, tmp_path):
    binary = tmp_path / 'new compiler output.exe'
    binary.write_bytes(b'EXPLICIT UNSIGNED COMPILER FIXTURE')
    monkeypatch.setattr(signing, '_windows', lambda: None)
    monkeypatch.setattr(signing, 'run_owned', lambda *a, **k: pytest.fail('wrong input was signed'))
    with pytest.raises(ValueError, match='unsigned compiler output'):
        signing.sign_file(binary, public_profile.value, expected_sha256='9' * 64)
    assert binary.read_bytes() == b'EXPLICIT UNSIGNED COMPILER FIXTURE'


def test_direct_sign_owns_selected_command_and_verifies_only_final_bytes(
        monkeypatch, public_profile, tmp_path):
    binary = tmp_path / 'new compiler output.exe'
    original = b'EXPLICIT UNSIGNED COMPILER FIXTURE'
    final = original + b'PUBLIC SIGNATURE FIXTURE'
    binary.write_bytes(original)
    calls = []
    monkeypatch.setattr(signing, '_windows', lambda: None)
    def sign(command, **kwargs):
        assert command == [str(public_profile.tool), 'sign', '/s', 'My',
            '/sha1', public_profile.value['certificate_sha1'], '/fd', 'SHA256',
            '/tr', public_profile.value['timestamp_url'], '/td', 'SHA256', str(binary)]
        assert kwargs['timeout'] == 120
        calls.append('sign')
        binary.write_bytes(final)
    def verify(path, profile):
        assert path == binary and path.read_bytes() == final
        calls.append('verify-final')
        return signature(final)
    monkeypatch.setattr(signing, 'run_owned', sign)
    monkeypatch.setattr(signing, 'verify', verify)
    result = signing.sign_file(binary, public_profile.value, expected_sha256=digest(original))
    assert calls == ['sign', 'verify-final']
    assert result['sha256'] == digest(final) and result['sha256'] != digest(original)


@pytest.mark.parametrize('failure', ['timeout', 'output'])
def test_owned_signer_budget_failure_keeps_streams_and_tool_until_confirmed_cleanup(
        monkeypatch, public_profile, failure):
    monkeypatch.setattr(signing, '_windows', lambda: None)
    events, streams = [], []
    class Pending(Exception):
        pass
    class Child:
        calls = 0
        def wait(self, timeout):
            pytest.fail('Budget refusal should happen before this synthetic wait')
        def close(self):
            self.calls += 1
            assert all(not stream.closed for stream in streams)
            events.append('close-' + str(self.calls))
            return self.calls > 1
    child = Child()
    def launch(command, **kwargs):
        assert kwargs['stdin_pipe'] is False
        streams.extend((kwargs['stdout'], kwargs['stderr']))
        if failure == 'output':
            streams[0].write(b'x' * 65)
            streams[0].flush()
        events.append('created')
        return child
    owner = SimpleNamespace(close=child.close)
    api = SimpleNamespace(JobProcess=launch, AudioCleanupPending=Pending,
                          pending_cleanup=lambda callback, message: SimpleNamespace(cleanup_owner=owner))
    monkeypatch.setattr(signing.maintenance, '_process_api', lambda: api)
    def quiescence(selected):
        assert selected is owner and all(not stream.closed for stream in streams)
        events.append('retained-cleanup')
        assert selected.close() is True
    monkeypatch.setattr(signing.maintenance, '_wait_for_cleanup', quiescence)
    times = iter((0.0, 2.0))
    monkeypatch.setattr(signing, 'time', SimpleNamespace(monotonic=lambda: next(times)))
    with signing.verified_tool(public_profile.value):
        with pytest.raises((ValueError, subprocess.TimeoutExpired)):
            signing.run_owned([str(public_profile.tool), 'EXPLICIT FIXTURE'], timeout=1, max_output=64)
        assert events == ['created', 'close-1', 'retained-cleanup', 'close-2']
        assert digest(public_profile.tool.read_bytes()) == public_profile.value['signtool_sha256']
    assert all(stream.closed for stream in streams)


def test_owned_signer_constructor_failure_waits_for_its_cleanup_owner(monkeypatch, public_profile):
    monkeypatch.setattr(signing, '_windows', lambda: None)
    events, streams = [], []
    owner = object()
    class Pending(Exception):
        cleanup_owner = owner
    def launch(command, **kwargs):
        streams.extend((kwargs['stdout'], kwargs['stderr']))
        events.append('construct')
        raise Pending()
    api = SimpleNamespace(JobProcess=launch, AudioCleanupPending=Pending)
    monkeypatch.setattr(signing.maintenance, '_process_api', lambda: api)
    def quiescence(selected):
        assert selected is owner and all(not stream.closed for stream in streams)
        events.append('cleanup-confirmed')
    monkeypatch.setattr(signing.maintenance, '_wait_for_cleanup', quiescence)
    with signing.verified_tool(public_profile.value):
        with pytest.raises(Pending):
            signing.run_owned([str(public_profile.tool), 'EXPLICIT FIXTURE'])
    assert events == ['construct', 'cleanup-confirmed']
    assert all(stream.closed for stream in streams)


def test_owned_capture_reads_bounded_utf8_only_after_confirmed_cleanup(monkeypatch, public_profile):
    monkeypatch.setattr(signing, '_windows', lambda: None)
    events, streams = [], []
    class Pending(Exception):
        pass
    class Child:
        def wait(self, timeout):
            assert 0 < timeout <= .1
            events.append('wait')
            return 0
        def close(self):
            assert all(not stream.closed for stream in streams)
            events.append('cleanup-confirmed')
            return True
    def launch(command, **kwargs):
        assert kwargs['stdin_pipe'] is False
        streams.extend((kwargs['stdout'], kwargs['stderr']))
        streams[0].write('{"proof":"Україна"}'.encode('utf-8'))
        streams[0].flush()
        return Child()
    monkeypatch.setattr(signing.maintenance, '_process_api',
                        lambda: SimpleNamespace(JobProcess=launch, AudioCleanupPending=Pending))
    result = signing.run_owned([str(public_profile.tool), 'EXPLICIT FIXTURE'], capture=True)
    assert result.stdout == '{"proof":"Україна"}'
    assert events == ['wait', 'cleanup-confirmed']
    assert all(stream.closed for stream in streams)
