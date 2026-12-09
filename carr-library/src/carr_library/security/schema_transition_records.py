"""Strict read-only pairing records shared by genuine V5 A and installed V6 B.

These local records bind one retained transaction; they never authenticate a
publisher or grant mutation authority. The caller must retain the independent
expected pairing digest and separately establish its required native leases.
"""
from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path
import re

from .. import managed_installation as managed_protocol
from ..backup_capacity import capacity
from ._files import TrustError, directory, json_value, read_bytes
from .schema_transition_snapshot import (
    DESTINATION_FINGERPRINT, SOURCE_FINGERPRINT)
from .updates import relative_path


MIGRATION = 'academic-edition-v5-v6'
MAX_RECORD = 16 * 1024


def _object(value, fields, name):
    if type(value) is not dict or set(value) != set(fields):
        raise TrustError('Unsupported ' + name + '.')
    return value


def _hash(value):
    if type(value) is not str or not re.fullmatch('[0-9a-f]{64}', value):
        raise TrustError('Invalid transition checksum.')
    return value


def _integer(value, minimum, maximum, name):
    if type(value) is not int or not minimum <= value <= maximum:
        raise TrustError('Invalid ' + name + '.')
    return value


def _record(path, expected):
    raw = read_bytes(path, MAX_RECORD)
    if sha256(raw).hexdigest() != _hash(expected):
        raise TrustError('The retained transition record changed.')
    return json_value(raw, maximum=MAX_RECORD)


def _absolute_root(value):
    if type(value) is not str or not Path(value).is_absolute():
        raise TrustError('Transition roots must be explicit absolute local paths.')
    root = directory(value)
    if str(root) != value or root == Path(root.anchor):
        raise TrustError('Transition roots must use their canonical local spelling.')
    return root


def _separate(*roots):
    # Windows short/long spellings (or alternative volume paths) may name
    # the same directory without a lexical ancestor relationship. The caller
    # has already admitted ordinary local directories; bind their identities
    # and those of their ancestors before trusting their separation.
    def identity(path):
        try:
            info = path.stat()
        except OSError:
            raise TrustError('Cannot establish transition root separation.') from None
        if not info.st_ino:
            raise TrustError('Cannot establish transition root separation.')
        return info.st_dev, info.st_ino

    locations = [(root, identity(root), {identity(parent) for parent in root.parents})
                 for root in roots]
    for index, (first, first_id, first_parents) in enumerate(locations):
        for second, second_id, second_parents in locations[index + 1:]:
            if (first.is_relative_to(second) or second.is_relative_to(first)
                    or first_id == second_id or first_id in second_parents
                    or second_id in first_parents):
                raise TrustError('Program, update work, live data and data staging must be separate.')


def _binding(value):
    _object(value, ('plan_target', 'plan_sha256', 'product', 'channel', 'migration',
        'bridge_source_commit', 'bridge_build', 'source_schema', 'source_fingerprint',
        'destination_schema', 'destination_fingerprint', 'application', 'capacity_profile'), 'transition binding')
    try:
        capacity(value['capacity_profile'])
    except ValueError as error:
        raise TrustError('Only the explicitly selected named capacity profile is accepted.') from error
    relative_path(value['plan_target'])
    _hash(value['plan_sha256'])
    if (value['migration'] != MIGRATION
            or type(value['source_schema']) is not int or value['source_schema'] != 5
            or type(value['destination_schema']) is not int or value['destination_schema'] != 6
            or value['source_fingerprint'] != SOURCE_FINGERPRINT
            or value['destination_fingerprint'] != DESTINATION_FINGERPRINT
            or type(value['bridge_source_commit']) is not str
            or not re.fullmatch('[0-9a-f]{40}', value['bridge_source_commit'])
            or any(type(value[key]) is not str
                   or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9._-]{0,127}', value[key])
                   for key in ('product', 'channel'))):
        raise TrustError('The pairing does not bind this fixed schema transition.')
    bridge_build = _integer(value['bridge_build'], 1, 2**63 - 1, 'bridge build')
    target = _object(value['application'], ('target', 'length', 'sha256', 'version',
        'build', 'source_commit', 'data_schema', 'notes'), 'paired application target')
    relative_path(target['target'])
    _hash(target['sha256'])
    _integer(target['length'], 1, 16 * 1024**3, 'application target size')
    _integer(target['build'], bridge_build + 1, 2**63 - 1, 'advancing application build')
    if (type(target['data_schema']) is not int or target['data_schema'] != 6
            or type(target['source_commit']) is not str
            or not re.fullmatch('[0-9a-f]{40}', target['source_commit'])
            or type(target['version']) is not str
            or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9.+_-]{0,63}', target['version'])
            or type(target['notes']) is not str or len(target['notes']) > 4096
            or any((ord(c) < 32 and c not in '\n\t') or 0x7F <= ord(c) <= 0x9F
                   or 0xD800 <= ord(c) <= 0xDFFF for c in target['notes'])):
        raise TrustError('The paired B identity or notes are invalid.')
    return value


def _fixed_record(value, filename, name):
    _object(value, ('file', 'sha256'), name)
    if value['file'] != filename:
        raise TrustError('The ' + name + ' must use its fixed filename.')
    return _hash(value['sha256'])


def _inputs(program, pairing_path, pairing_sha256):
    pairing_path = Path(pairing_path)
    if not pairing_path.is_absolute() or pairing_path.name != 'pairing.json':
        raise TrustError('Use the exact paired transition record.')
    work = directory(pairing_path.parent)
    value = _object(_record(pairing_path, pairing_sha256),
        ('schema', 'kind', 'phase', 'transaction', 'program_root', 'update_work',
         'live_root', 'prepared', 'program_proof', 'wrapper_sha256',
         'setup_receipt', 'binding'), 'managed schema pairing')
    token = value['transaction']
    if (type(value['schema']) is not int or value['schema'] != 1
            or value['kind'] != 'carr-managed-schema-pairing'
            or value['phase'] != 'PREPARED_V5_ONLY'
            or type(token) is not str or not re.fullmatch('[0-9a-f]{32}', token)
            or _absolute_root(value['program_root']) != program):
        raise TrustError('The pairing belongs to another program or transition.')
    live = _absolute_root(value['live_root'])
    update_work = _absolute_root(value['update_work'])
    if work != live.parent / ('.resonance-schema-' + token):
        raise TrustError('The data work directory does not match the exact live-data sibling.')
    _separate(program, update_work, live, work)
    binding = _binding(value['binding'])
    limits = capacity(binding['capacity_profile'])
    prepared_digest = _fixed_record(value['prepared'], 'prepared.json', 'preparation record')
    proof_digest = _fixed_record(value['program_proof'], managed_protocol.PROOF_FILE, 'program proof')
    receipt_digest = _fixed_record(value['setup_receipt'], 'setup-build.json', 'setup receipt')
    _hash(value['wrapper_sha256'])
    previous = directory(program.parent / ('.resonance-previous-' + token))
    proof_path = previous / managed_protocol.PROOF_FILE
    proof_raw = read_bytes(proof_path, managed_protocol.MAX_PROOF)
    proof = managed_protocol.decode_proof(proof_raw, proof_digest)
    if (proof['transaction'] != token or Path(proof['root']) != program
            or proof['new']['source_commit'] != binding['application']['source_commit']
            or proof['new']['version'] != binding['application']['version']):
        raise TrustError('The captured program proof is not the paired B transaction.')
    stage = directory(update_work / ('stage-' + token))
    receipt_path = stage / 'setup-build.json'
    receipt_raw = read_bytes(receipt_path, 128 * 1024)
    if sha256(receipt_raw).hexdigest() != receipt_digest:
        raise TrustError('The authenticated unpacked setup receipt changed.')

    prepared = _object(_record(work / 'prepared.json', prepared_digest),
        ('schema', 'kind', 'status', 'transaction', 'intent_sha256', 'live_root',
         'backup', 'staged'), 'prepared transition data')
    if (type(prepared['schema']) is not int or prepared['schema'] != 1
            or prepared['kind'] != 'carr-prepared-schema-transition-data'
            or prepared['status'] != 'PREPARED_V5_ONLY'
            or prepared['transaction'] != token or prepared['live_root'] != str(live)):
        raise TrustError('The prepared data belongs to another transaction.')
    backup = _object(prepared['backup'], ('directory', 'manifest_sha256'), 'pre-migration backup')
    _hash(backup['manifest_sha256'])
    staged = _object(prepared['staged'], ('directory', 'schema', 'fingerprint',
        'database_sha256', 'database_bytes'), 'prepared staged catalog')
    if (backup['directory'] != 'backup-v5' or staged['directory'] != 'staged-data'
            or type(staged['schema']) is not int or staged['schema'] != 5
            or staged['fingerprint'] != SOURCE_FINGERPRINT):
        raise TrustError('Only the fixed independent V5 data copy may be opened.')
    _integer(staged['database_bytes'], 1, limits['database'], 'prepared catalog size')
    _hash(staged['database_sha256'])
    staged_root, backup_root = directory(work / 'staged-data'), directory(work / 'backup-v5')
    if staged_root.stat().st_dev != live.stat().st_dev:
        raise TrustError('Staged and live data must share the original filesystem.')
    intent = _object(_record(work / 'intent.json', prepared['intent_sha256']),
        ('schema', 'kind', 'transaction', 'live_root', 'binding', 'source_database'),
        'transition data intent')
    if (type(intent['schema']) is not int or intent['schema'] != 1
            or intent['kind'] != 'carr-schema-transition-data-intent'
            or intent['transaction'] != token or intent['live_root'] != str(live)
            or intent['binding'] != binding):
        raise TrustError('The data intent is not bound to the exact paired program plan.')
    source = _object(intent['source_database'], ('bytes', 'sha256', 'identity'), 'observed V5 source')
    _integer(source['bytes'], 1, limits['database'], 'observed source size')
    _hash(source['sha256'])
    identity = source['identity']
    if (type(identity) is not list or len(identity) != 6
            or any(type(item) is not int for item in identity)
            or identity[2] != source['bytes'] or identity[5] != 1):
        raise TrustError('The original V5 observation identity is invalid.')
    return dict(pairing=value, prepared=prepared, intent=intent, proof=proof,
                work=work, live=live, update_work=update_work, stage=stage,
                previous=previous, proof_path=proof_path, receipt_path=receipt_path,
                receipt_raw=receipt_raw, staged_root=staged_root, backup_root=backup_root,
                namespace={str(path): (path.stat().st_dev, path.stat().st_ino)
                    for path in (program, update_work, live, work, previous, stage,
                                 staged_root, backup_root)})


