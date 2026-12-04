"""Local preparation tests use tiny inert bytes; no model or native qualification."""
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import zipfile

import pytest

from carr_library.audio import omnivoice_avx2_contract as contract
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.model_manifest import LocalModelManifest
from carr_library.audio.omnivoice_avx2 import _toolkit

from carr_library.audio import omnivoice_avx2_setup as prepare


def row(data):
    return {'bytes': len(data), 'sha256': sha256(data).hexdigest()}


def archive_bytes(entries):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED) as archive:
        for name, content in entries:
            if isinstance(name, str):
                # ZipInfo normalizes host separators and truncates NUL during
                # construction. Keep the intended raw archive spelling so the
                # reader, on either OS, receives the actual adversarial bytes.
                item = zipfile.ZipInfo(name)
                item.orig_filename = item.filename = name
            else:
                item = name
            archive.writestr(item, content)
    return stream.getvalue()


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    payload = {name: ('inert test input:' + name).encode('ascii') for name in contract.ASSETS}
    monkeypatch.setattr(contract, 'ASSETS', {name: row(data) for name, data in payload.items()})
    entries = [(prepare.PREFIX + build + '/' + member, payload[target])
               for build in ('build-a', 'build-b') for target, member in prepare.BUILD_MEMBERS.items()]
    entries += [(prepare.PREFIX + 'build-a/abi-layout.exe', b'never execute or copy')]
    archive = tmp_path / 'original.zip'
    archive.write_bytes(archive_bytes(entries))
    pin = dict(contract.PRODUCER_ARTIFACT, **row(archive.read_bytes()))
    monkeypatch.setattr(contract, 'PRODUCER_ARTIFACT', pin)
    model, tokenizer = tmp_path / 'model.gguf', tmp_path / 'tokenizer.gguf'
    model.write_bytes(payload[prepare.MODEL])
    tokenizer.write_bytes(payload[prepare.TOKENIZER])
    target = tmp_path / 'toolkit'
    return archive, model, tokenizer, target, payload, entries


def run(inputs, **options):
    return prepare.prepare(*inputs[:4], personal_noncommercial=True, **options)


def assert_unpublished(inputs):
    assert not inputs[3].exists()
    assert not list(inputs[3].parent.glob('.omnivoice-toolkit-*'))


def repin_archive(inputs, monkeypatch, entries):
    data = archive_bytes(entries)
    inputs[0].write_bytes(data)
    monkeypatch.setattr(contract, 'PRODUCER_ARTIFACT',
                        dict(contract.PRODUCER_ARTIFACT, **row(data)))


def test_complete_toolkit_copies_only_six_exact_inputs_and_original_notices(inputs):
    receipt = run(inputs)
    artifact, model, tokenizer, target, payload, _ = inputs
    assert receipt['status'] == 'LOCAL_TOOLKIT_PREPARED'
    assert receipt['producer'] == contract.PRODUCER_ARTIFACT
    assert receipt['archive'] == row(artifact.read_bytes())
    assert len(receipt['archive_inventory']['selected']) == 8
    assert receipt['native_execution'] == receipt['profile_registration'] == 'NOT_RUN'
    manifest = _toolkit(LocalModelManifest.load(target / contract.TOOLKIT_MANIFEST,
                                              expected_sha256=receipt['manifest_sha256']))
    assert manifest.verify(require_complete=True, require_unlinked=True)['files'] == 6
    assert {p.relative_to(target).as_posix() for p in target.rglob('*') if p.is_file()} == (
        set(payload) | {contract.TOOLKIT_MANIFEST})
    for name, data in payload.items():
        assert (target / name).read_bytes() == data
        assert (target / name).stat().st_nlink == 1
    assert not os.path.samefile(model, target / prepare.MODEL)
    assert not os.path.samefile(tokenizer, target / prepare.TOKENIZER)


@pytest.mark.parametrize('accepted', [False, None, 1, 'true'])
def test_acknowledgement_is_explicit_and_precedes_any_path_access(tmp_path, accepted):
    with pytest.raises(PermissionError):
        prepare.prepare(tmp_path / 'absent.zip', tmp_path / 'absent.model',
                        tmp_path / 'absent.codec', tmp_path / 'output',
                        personal_noncommercial=accepted)
    assert list(tmp_path.iterdir()) == []


def test_whole_zip_authentication_precedes_zip_parser_and_extraction(inputs, monkeypatch):
    data = bytearray(inputs[0].read_bytes())
    data[-1] ^= 1
    inputs[0].write_bytes(data)
    monkeypatch.setattr(prepare.zipfile, 'ZipFile',
                        lambda *a, **k: pytest.fail('Unauthenticated archive reached the parser.'))
    with pytest.raises(ValueError, match='pinned byte identity'):
        run(inputs)
    assert_unpublished(inputs)


@pytest.mark.parametrize('which', [0, 1, 2])
def test_source_hardlink_is_not_an_independent_approved_input(inputs, which):
    os.link(inputs[which], inputs[which].with_suffix('.alias'))
    with pytest.raises(ValueError, match='independent regular file'):
        run(inputs)
    assert_unpublished(inputs)


@pytest.mark.parametrize('which', [1, 2])
def test_same_size_modified_model_does_not_publish(inputs, which):
    value = bytearray(inputs[which].read_bytes())
    value[0] ^= 1
    inputs[which].write_bytes(value)
    with pytest.raises(ValueError, match='pinned byte identity'):
        run(inputs)
    assert_unpublished(inputs)


@pytest.mark.parametrize('selected', list(prepare.BUILD_MEMBERS.values()))
def test_both_original_native_builds_must_match_fixed_bytes(inputs, monkeypatch, selected):
    entries = [(name, content[:-1] + bytes([content[-1] ^ 1])
                if name == prepare.PREFIX + 'build-b/' + selected else content)
               for name, content in inputs[-1]]
    repin_archive(inputs, monkeypatch, entries)
    with pytest.raises(ValueError, match='pinned byte identity'):
        run(inputs)
    assert_unpublished(inputs)


def test_missing_second_build_is_not_satisfied_by_a_first_build_copy(inputs, monkeypatch):
    entries = [(name, content) for name, content in inputs[-1] if '/build-b/' not in name]
    repin_archive(inputs, monkeypatch, entries)
    with pytest.raises(ValueError, match='complete independent native pair'):
        run(inputs)
    assert_unpublished(inputs)


@pytest.mark.parametrize('name', ['../escape', '/absolute', 'a//b', 'a/./b', 'a/../b',
                                   'a\\b', 'a/file:stream', 'NUL', 'a/\x00truncated'])
def test_unsafe_original_member_spellings_rejected(inputs, monkeypatch, name):
    repin_archive(inputs, monkeypatch, inputs[-1] + [(name, b'x')])
    with zipfile.ZipFile(io.BytesIO(inputs[0].read_bytes())) as archive:
        assert archive.infolist()[-1].orig_filename == name
    with pytest.raises((ValueError, zipfile.BadZipFile)):
        run(inputs)
    assert_unpublished(inputs)


def test_case_alias_cannot_replace_selected_native_member(inputs, monkeypatch):
    name, data = inputs[-1][0]
    repin_archive(inputs, monkeypatch, inputs[-1] + [(name.upper(), data)])
    with pytest.raises(ValueError, match='alias'):
        run(inputs)
    assert_unpublished(inputs)


def test_zip_symlink_member_is_never_materialized(inputs, monkeypatch):
    linked = zipfile.ZipInfo('unselected-link')
    linked.create_system = 3
    linked.external_attr = (stat.S_IFLNK | 0o777) << 16
    repin_archive(inputs, monkeypatch, inputs[-1] + [(linked, b'../outside')])
    with pytest.raises(ValueError, match='link'):
        run(inputs)
    assert_unpublished(inputs)


@pytest.mark.parametrize('limit', ['MAX_MEMBERS', 'MAX_MEMBER_BYTES', 'MAX_EXPANDED_BYTES'])
def test_finite_inventory_and_expansion_budgets(inputs, monkeypatch, limit):
    monkeypatch.setattr(prepare, limit, 1)
    with pytest.raises(ValueError, match='members|expansion budget'):
        run(inputs)
    assert_unpublished(inputs)


def test_crc_of_unselected_executable_is_still_checked(inputs, monkeypatch):
    data = bytearray(inputs[0].read_bytes())
    marker = b'never execute or copy'
    at = data.index(marker)
    data[at] ^= 1
    inputs[0].write_bytes(data)
    monkeypatch.setattr(contract, 'PRODUCER_ARTIFACT',
                        dict(contract.PRODUCER_ARTIFACT, **row(data)))
    with pytest.raises(zipfile.BadZipFile, match='CRC'):
        run(inputs)
    assert_unpublished(inputs)


def test_existing_destination_is_preserved(inputs):
    inputs[3].mkdir()
    marker = inputs[3] / 'owner.txt'
    marker.write_text('existing user bytes')
    with pytest.raises(ValueError, match='new, absent'):
        run(inputs)
    assert marker.read_text() == 'existing user bytes'
    assert not list(inputs[3].parent.glob('.omnivoice-toolkit-*'))


def test_late_destination_collision_preserves_other_writer(inputs, monkeypatch):
    publish = prepare.publish_noreplace
    def collision(stage, destination, **options):
        destination.mkdir()
        (destination / 'owner.txt').write_text('other writer')
        return publish(stage, destination, **options)
    monkeypatch.setattr(prepare, 'publish_noreplace', collision)
    with pytest.raises(FileExistsError):
        run(inputs)
    assert (inputs[3] / 'owner.txt').read_text() == 'other writer'
    assert not list(inputs[3].parent.glob('.omnivoice-toolkit-*'))


def test_cancellation_after_archive_before_model_copy_removes_private_stage(inputs, monkeypatch):
    stopped = [False]
    extract = prepare._extract
    def stop_after_archive(*args):
        result = extract(*args)
        stopped[0] = True
        return result
    monkeypatch.setattr(prepare, '_extract', stop_after_archive)
    with pytest.raises(RenderCancelled):
        run(inputs, cancelled=lambda: stopped[0])
    assert_unpublished(inputs)


def test_no_space_refuses_before_copy_or_native_activation(inputs, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(prepare.shutil, 'disk_usage', lambda path: SimpleNamespace(free=0))
    with pytest.raises(ValueError, match='insufficient free space'):
        run(inputs)
    assert_unpublished(inputs)


@pytest.mark.parametrize('mutation', ['family', 'asset', 'settings', 'revision', 'trust', 'extra'])
def test_saved_toolkit_requires_exact_complete_runtime_family(inputs, mutation):
    run(inputs)
    path = inputs[3] / contract.TOOLKIT_MANIFEST
    document = json.loads(path.read_text('utf-8'))
    if mutation == 'family':
        document['model_id'] = 'legacy-omnivoice'
    elif mutation == 'asset':
        document['files']['native/libomnivoice.dll'] = '0' * 64
    elif mutation == 'settings':
        document['settings']['producer_commit'] = '0' * 40
    elif mutation == 'revision':
        document['revision'] = '0' * 64
    elif mutation == 'trust':
        document['trusted_weights'] = False
    else:
        (inputs[3] / 'unexpected.exe').write_bytes(b'not admitted')
    path.write_text(json.dumps(document), encoding='utf-8')
    with pytest.raises(ValueError):
        manifest = _toolkit(LocalModelManifest.load(path))
        manifest.verify(require_complete=True, require_unlinked=True)

def test_packaging_cli_prepares_through_installed_service_with_same_original_bytes(inputs, monkeypatch, capsys):
    import sys
    path = Path(__file__).resolve().parents[2] / 'packaging' / 'prepare_omnivoice_avx2_toolkit.py'
    spec = importlib.util.spec_from_file_location('omnivoice_toolkit_cli_contract', path)
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    monkeypatch.setattr(sys, 'argv', [str(path), '--artifact', str(inputs[0]),
        '--model', str(inputs[1]), '--tokenizer', str(inputs[2]),
        '--destination', str(inputs[3]), '--acknowledge-personal-noncommercial'])
    entry.main()
    receipt = json.loads(capsys.readouterr().out)
    assert receipt['status'] == 'LOCAL_TOOLKIT_PREPARED'
    assert receipt['manifest'] == str(inputs[3] / contract.TOOLKIT_MANIFEST)
    assert receipt['archive'] == row(inputs[0].read_bytes())
    assert receipt['native_execution'] == receipt['profile_registration'] == 'NOT_RUN'
    for name, data in inputs[4].items():
        assert (inputs[3] / name).read_bytes() == data


def _same_size_change(path):
    raw = path.read_bytes()
    assert raw
    changed = bytes([raw[0] ^ 1]) + raw[1:]
    path.write_bytes(changed)
    assert path.stat().st_size == len(raw)
    return changed


def test_payload_write_in_publication_stop_callback_cannot_return_prepared(inputs, monkeypatch):
    original = prepare.publish_noreplace
    armed = []

    def publication(stage, destination, **options):
        armed.append(stage)
        return original(stage, destination, **options)

    changed = []

    def stopped():
        if armed and not changed:
            changed.append(_same_size_change(armed[0] / prepare.MODEL))
        return False

    monkeypatch.setattr(prepare, 'publish_noreplace', publication)
    with pytest.raises(ValueError, match='Checksum mismatch'):
        run(inputs, cancelled=stopped)
    assert len(changed) == 1
    assert inputs[1].read_bytes() == inputs[4][prepare.MODEL]
    assert_unpublished(inputs)


def test_payload_write_after_actual_directory_flush_is_rechecked_before_commit(inputs, monkeypatch):
    from carr_library.audio import jobs
    original = jobs._sync_directory
    changed = []

    def flush(path):
        original(path)
        path = Path(path)
        if path.name == 'toolkit' and path.parent.name.startswith('.omnivoice-toolkit-') and not changed:
            changed.append(_same_size_change(path / prepare.TOKENIZER))

    monkeypatch.setattr(jobs, '_sync_directory', flush)
    with pytest.raises(ValueError, match='Checksum mismatch'):
        run(inputs)
    assert len(changed) == 1
    assert inputs[2].read_bytes() == inputs[4][prepare.TOKENIZER]
    assert_unpublished(inputs)


@pytest.mark.parametrize('changed_name', ['payload', 'manifest'])
def test_post_commit_change_cannot_produce_a_prepared_success_receipt(inputs, monkeypatch, changed_name):
    original = prepare.publish_noreplace
    changed = []

    def publication(stage, destination, **options):
        result = original(stage, destination, **options)
        if changed_name == 'payload':
            path = destination / prepare.MODEL
            changed.append((path, _same_size_change(path)))
        else:
            path = destination / contract.TOOLKIT_MANIFEST
            raw = path.read_bytes() + b' '
            path.write_bytes(raw)
            changed.append((path, raw))
        return result

    monkeypatch.setattr(prepare, 'publish_noreplace', publication)
    with pytest.raises(ValueError):
        run(inputs)
    assert len(changed) == 1 and inputs[3].is_dir()
    assert changed[0][0].read_bytes() == changed[0][1]
    assert inputs[1].read_bytes() == inputs[4][prepare.MODEL]
    assert inputs[2].read_bytes() == inputs[4][prepare.TOKENIZER]
    assert not list(inputs[3].parent.glob('.omnivoice-toolkit-*'))


def test_post_commit_primary_failure_is_preserved_without_false_prepared_receipt(inputs, monkeypatch):
    original = prepare.publish_noreplace
    first = OSError('Original directory publication sync failure.')

    def publication(stage, destination, **options):
        original(stage, destination, **options)
        raise first

    monkeypatch.setattr(prepare, 'publish_noreplace', publication)
    with pytest.raises(OSError) as caught:
        run(inputs)
    assert caught.value is first
    assert inputs[3].is_dir()
    for name, raw in inputs[4].items():
        assert (inputs[3] / name).read_bytes() == raw
    assert not list(inputs[3].parent.glob('.omnivoice-toolkit-*'))


@pytest.mark.parametrize('late_change', ['payload', 'extra-member'])
def test_final_verification_retains_earlier_payload_and_complete_inverse_until_receipt(
        inputs, monkeypatch, late_change):
    from carr_library.audio import model_manifest
    original = model_manifest._digest_snapshot
    observed, prevented = [], []
    last = inputs[3] / sorted(contract.ASSETS)[-1]
    changed = inputs[3] / prepare.MODEL

    def snapshot(path, **options):
        result = original(path, **options)
        if Path(path) == last and not observed and not prevented:
            if late_change == 'payload':
                try:
                    raw = _same_size_change(changed)
                except PermissionError:
                    # A held Windows reader prevents this actual writer.
                    prevented.append(True)
                else:
                    observed.append(raw)
            else:
                extra = inputs[3] / 'native' / 'late-unlisted.exe'
                extra.write_bytes(b'inert unlisted file, never executed')
                observed.append(extra.read_bytes())
        return result

    monkeypatch.setattr(model_manifest, '_digest_snapshot', snapshot)
    try:
        receipt = run(inputs)
    except (OSError, ValueError, RuntimeError):
        assert observed and not prevented
        assert inputs[3].is_dir()
    else:
        assert late_change == 'payload' and prevented == [True] and not observed
        assert receipt['status'] == 'LOCAL_TOOLKIT_PREPARED'
        for name, raw in inputs[4].items():
            assert (inputs[3] / name).read_bytes() == raw
    assert inputs[1].read_bytes() == inputs[4][prepare.MODEL]
    assert inputs[2].read_bytes() == inputs[4][prepare.TOKENIZER]
    assert not list(inputs[3].parent.glob('.omnivoice-toolkit-*'))
