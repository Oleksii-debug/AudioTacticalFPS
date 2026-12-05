"""Prepare the explicit OmniVoice AVX2/FMA toolkit from reviewed local bytes.

No acquisition, build, native loading, subprocess, profile registration or
inference occurs here. The original producer ZIP is authenticated before ZIP
parsing; both independent builds and their original notices must match the
fixed runtime contract. Only four build-a members and two supplied GGUF files
are copied to a fresh, complete, atomically published toolkit.
"""
from __future__ import annotations

from contextlib import ExitStack
from hashlib import sha256
import argparse
import json
import os
from pathlib import Path
import shutil
import stat
import zipfile

from . import omnivoice_avx2_contract as contract
from .jobs import (_json_bytes, atomic_json, check_cancelled, checked_directory,
    file_identity, publish_noreplace, regular_file, verified_reader, _replacement_identity)
from .model_manifest import LocalModelManifest, _complete_inventory, local_path
from .models import digest
from .omnivoice_avx2 import _private_stage, _toolkit
from .paths import filename_component

PREFIX = 'omnivoice-cpu-observations/'
BUILD_MEMBERS = {
    'native/libomnivoice.dll': 'libomnivoice.dll',
    'native/capability.exe': 'capability.exe',
    'notices/LICENSE-omnivoice.txt': 'LICENSE-OmniVoice.txt',
    'notices/LICENSE-ggml.txt': 'LICENSE-ggml.txt',
}
MODEL = 'models/omnivoice-base-Q4_K_M.gguf'
TOKENIZER = 'models/omnivoice-tokenizer-Q4_K_M.gguf'
MAX_MEMBERS = 4096
MAX_MEMBER_BYTES = 128 * 1024**2
MAX_EXPANDED_BYTES = 512 * 1024**2
DISK_RESERVE = 16 * 1024**2
BLOCK = 1024**2


def _require(value, message):
    if not value:
        raise ValueError(message)


def _hash_stream(stream, expected, cancelled, *, output=None):
    """Read exactly the pinned byte count and detect trailing or short data."""
    observed, total = sha256(), 0
    while True:
        check_cancelled(cancelled)
        block = stream.read(min(BLOCK, expected['bytes'] - total + 1))
        if not block:
            break
        total += len(block)
        _require(total <= expected['bytes'], 'A selected local input exceeds its pinned size.')
        observed.update(block)
        if output is not None:
            written = output.write(block)
            _require(written == len(block), 'A toolkit copy did not accept the complete input.')
    _require(total == expected['bytes'] and observed.hexdigest() == expected['sha256'],
             'A selected local input differs from its pinned byte identity.')
    check_cancelled(cancelled)
    return {'bytes': total, 'sha256': observed.hexdigest()}


def _input(path, expected):
    path = local_path(path)
    info = regular_file(path)
    _require(info.st_nlink == 1 and info.st_size == expected['bytes'],
             'A selected input must be an independent regular file of the pinned size.')
    return path, file_identity(info)


def _copy_regular(source, target, expected, cancelled):
    source, identity = _input(source, expected)
    target.parent.mkdir(parents=True, exist_ok=True)
    with contract.closing_primary(target.open('xb')) as output:
        with verified_reader(source, expected_identity=identity) as incoming:
            actual = _hash_stream(incoming, expected, cancelled, output=output)
        output.flush()
        os.fsync(output.fileno())
    return actual


def _member_name(item):
    name = item.orig_filename
    _require(name == item.filename and 1 <= len(name) <= 512
             and '\\' not in name and '\x00' not in name and not name.startswith('/'),
             'The original artifact has normalized or invalid member spelling.')
    components = name[:-1].split('/') if name.endswith('/') else name.split('/')
    _require(1 <= len(components) <= 12 and all(part not in ('', '.', '..') for part in components),
             'The original artifact has an unsafe or excessively nested member.')
    for part in components:
        filename_component(part)
    return '/'.join(components)


def _extract(stream, stage, cancelled):
    expected = {PREFIX + label + '/' + member: (label, target)
                for label in ('build-a', 'build-b') for target, member in BUILD_MEMBERS.items()}
    seen, selected, expanded = set(), {}, 0
    with contract.closing_primary(zipfile.ZipFile(stream)) as archive:
        entries = archive.infolist()
        _require(1 <= len(entries) <= MAX_MEMBERS, 'The original artifact has too many members.')
        for item in entries:
            check_cancelled(cancelled)
            name = _member_name(item)
            mode = (item.external_attr >> 16) & 0xffff
            _require(name.casefold() not in seen and not item.flag_bits & 1
                     and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                     and stat.S_IFMT(mode) in (0, stat.S_IFREG, stat.S_IFDIR),
                     'The original artifact contains an alias, link or unsupported member.')
            seen.add(name.casefold())
            expanded += item.file_size
            _require(0 <= item.file_size <= MAX_MEMBER_BYTES and expanded <= MAX_EXPANDED_BYTES,
                     'The original artifact exceeds its finite expansion budget.')
            if item.is_dir():
                _require(item.file_size == 0 and name not in expected,
                         'An artifact directory carries selected or unexpected bytes.')
                continue
            _require(not stat.S_ISDIR(mode), 'An artifact file claims directory metadata.')
            selection = expected.get(name)
            with ExitStack() as held:
                incoming = held.enter_context(contract.closing_primary(archive.open(item)))
                output = None
                if selection is not None:
                    label, target_name = selection
                    pinned = contract.ASSETS[target_name]
                    _require(item.file_size == pinned['bytes'], 'A native artifact member has another size.')
                    if label == 'build-a':
                        target = stage / target_name
                        target.parent.mkdir(parents=True, exist_ok=True)
                        output = held.enter_context(contract.closing_primary(target.open('xb')))
                    row = _hash_stream(incoming, pinned, cancelled, output=output)
                    selected[name] = row
                else:
                    # Read even unselected members through EOF to validate CRCs.
                    total = 0
                    while block := incoming.read(BLOCK):
                        check_cancelled(cancelled)
                        total += len(block)
                        _require(total <= item.file_size, 'An expanded artifact member exceeds its declaration.')
                    _require(total == item.file_size, 'An original artifact member is truncated.')
                if output is not None:
                    output.flush()
                    os.fsync(output.fileno())
    _require(set(selected) == set(expected), 'The original artifact lacks a complete independent native pair.')
    for target, member in BUILD_MEMBERS.items():
        _require(selected[PREFIX + 'build-a/' + member] == selected[PREFIX + 'build-b/' + member],
                 'The two original builds do not reproduce the fixed bytes.')
    return {'members': len(seen), 'expanded_bytes': expanded, 'selected': selected}


def required_disk_bytes():
    """Complete output and the existing reserve, shared with operation admission."""
    return sum(row['bytes'] for row in contract.ASSETS.values()) + 65536 + DISK_RESERVE


def prepare(artifact, model, tokenizer, destination, *, personal_noncommercial,
            cancelled=lambda: False):
    """Return the manifest and authenticated receipt; never replace an output."""
    if personal_noncommercial is not True:
        raise PermissionError('Explicitly acknowledge the reviewed personal noncommercial OmniVoice toolkit.')
    check_cancelled(cancelled)
    destination = local_path(destination, must_exist=False)
    parent = checked_directory(destination.parent)
    parent_info = parent.stat()
    parent_identity = (parent_info.st_dev, parent_info.st_ino)
    _require(not os.path.lexists(destination), 'Choose a new, absent toolkit destination.')
    required = required_disk_bytes()
    _require(shutil.disk_usage(parent).free >= required, 'There is insufficient free space for the complete toolkit.')
    artifact, identity = _input(artifact, contract.PRODUCER_ARTIFACT)
    with _private_stage(parent, '.omnivoice-toolkit-') as private:
        stage = private / 'toolkit'
        stage.mkdir()
        # Authentication precedes construction of ZipFile or member extraction.
        with verified_reader(artifact, expected_identity=identity) as incoming:
            archive = _hash_stream(incoming, contract.PRODUCER_ARTIFACT, cancelled)
            incoming.seek(0)
            inventory = _extract(incoming, stage, cancelled)
        copies = {
            MODEL: _copy_regular(model, stage / MODEL, contract.ASSETS[MODEL], cancelled),
            TOKENIZER: _copy_regular(tokenizer, stage / TOKENIZER, contract.ASSETS[TOKENIZER], cancelled),
        }
        files = {name: row['sha256'] for name, row in contract.ASSETS.items()}
        settings = dict(contract.TOOLKIT_SETTINGS)
        document = {'schema_version': 1, 'engine': 'kx47-omnivoice',
            'model_id': contract.FAMILY, 'revision': digest({'files': files, 'settings': settings}),
            'license': contract.LICENSE, 'files': files, 'settings': settings,
            'license_accepted': True, 'trusted_weights': True, 'personal_noncommercial': True}
        manifest_sha = sha256(_json_bytes(document)).hexdigest()
        atomic_json(stage / contract.TOOLKIT_MANIFEST, document,
                    guard=lambda: check_cancelled(cancelled))

        def verify_toolkit(root):
            manifest = _toolkit(LocalModelManifest.load(root / contract.TOOLKIT_MANIFEST,
                                expected_sha256=manifest_sha, max_bytes=65536))
            # Keep every original reader alive while later hash/Stop callbacks
            # run, then check the complete inverse without another caller callback.
            # These readers settle before the directory is renamed.
            with ExitStack() as held:
                for path in (manifest.path, *(manifest.asset(name) for name in contract.ASSETS)):
                    held.enter_context(verified_reader(path))
                result = manifest.verify(require_complete=True, require_unlinked=True, cancelled=cancelled)
                actual = _complete_inventory(manifest.root, manifest.path, cancelled=lambda: False)
                _require(actual == set(dict(manifest.files)),
                         'The complete toolkit inventory changed during verification.')
                return result

        verified = verify_toolkit(stage)
        stage_identity = _replacement_identity(stage.stat())

        def publication_guard():
            # The caller's Stop callback can run after the first verification or
            # directory flush. Re-admit the exact manifest and complete payload
            # after it, rather than treating directory identity as file content.
            check_cancelled(cancelled)
            _require(verify_toolkit(stage) == verified,
                     'The complete toolkit changed before publication.')
            return False

        publish_noreplace(stage, destination, cancelled=publication_guard,
            expected_stage_identity=stage_identity, expected_parent_identity=parent_identity)
        published = checked_directory(destination).stat()
        _require((published.st_dev, published.st_ino) == stage_identity[:2],
                 'The published toolkit directory changed.')
        _require(verify_toolkit(destination) == verified,
                 'The complete published toolkit changed.')
        final_parent = checked_directory(destination.parent).stat()
        final_root = checked_directory(destination).stat()
        _require((final_parent.st_dev, final_parent.st_ino) == parent_identity
                 and (final_root.st_dev, final_root.st_ino) == stage_identity[:2],
                 'The published toolkit paths changed before the receipt.')
    return {'schema': 1, 'status': 'LOCAL_TOOLKIT_PREPARED',
        'runtime_family': contract.FAMILY, 'manifest': str(destination / contract.TOOLKIT_MANIFEST),
        'manifest_sha256': verified['manifest_sha256'],
        'producer': dict(contract.PRODUCER_ARTIFACT), 'archive': archive,
        'archive_inventory': inventory, 'models': copies,
        'native_execution': 'NOT_RUN', 'profile_registration': 'NOT_RUN'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifact', required=True, type=Path)
    parser.add_argument('--model', required=True, type=Path)
    parser.add_argument('--tokenizer', required=True, type=Path)
    parser.add_argument('--destination', required=True, type=Path)
    parser.add_argument('--acknowledge-personal-noncommercial', action='store_true')
    args = parser.parse_args()
    receipt = prepare(args.artifact, args.model, args.tokenizer, args.destination,
                      personal_noncommercial=args.acknowledge_personal_noncommercial)
    print(json.dumps(receipt, sort_keys=True, ensure_ascii=True, allow_nan=False))


if __name__ == '__main__':
    main()
