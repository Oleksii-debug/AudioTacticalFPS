"""Fixed public Hy-MT3 acquisition and retained byte-identity helpers.

No model or native process is executed here. The ordinary setup's reviewed
download, plain-path, held-reader and exact archive primitives are reused with
this distinct compiled source lock; its old family entrypoints are never called.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import shutil
import stat

FAMILY = 'hymt3-7b-q8_0-public-prospective'
ORIGIN = 'http://127.0.0.1:18095'
HOST, PORT = '127.0.0.1', 18095
LOCK_SHA256 = '286a5de22bcf37ab47efccd59a637035f36d4bdb18e1b21b8b97f3458ce5f135'
MODEL_NAME = 'Hy-MT3-7B-Q8_0.gguf'
RECIPE_INPUT = 'carr-library/packaging/hymt3-qualification/evaluation-recipes.json'
RECIPE_INPUT_SHA256 = '478e6e23fcdd996c607e9f48e1fbeb57da32a9964037541708936e9005da227f'
MAX_SMALL = 128 * 1024
MAX_FILE = 10 * 1024**3
RESERVE = 512 * 1024**2


def digest(raw):
    return sha256(raw).hexdigest()


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('Duplicate qualification JSON field.')
        result[key] = value
    return result


def decode(raw):
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite JSON.')))
        def check(item):
            if type(item) is float and not math.isfinite(item):
                raise ValueError('Nonfinite JSON number.')
            if type(item) is str:
                item.encode('utf-8', errors='strict')
            elif type(item) is dict:
                for key, child in item.items():
                    check(key)
                    check(child)
            elif type(item) is list:
                for child in item:
                    check(child)
        check(value)
        return value
    except RecursionError as exc:
        raise ValueError('JSON nesting exceeds the allowance.') from exc


def check_cancel(cancelled):
    if cancelled():
        raise InterruptedError('Hy-MT3 qualification cancelled.')


def retain(primary, later, label):
    if primary is None:
        return later
    if later is not primary:
        try:
            note = label + ': ' + type(later).__name__ + ': ' + str(later)
            previous = getattr(primary, '__notes__', ())
            if isinstance(previous, (tuple, list)) and note not in previous and len(previous) < 32:
                primary.add_note(note)
        except BaseException:
            pass
    return primary

def error_text(error):
    try:
        return (type(error).__name__ + ': ' + str(error))[:4096]
    except BaseException as later:
        retain(error, later, 'Original error formatting')
        return type(error).__name__ + ': original message unavailable'


def load_lock(product):
    path = Path(product) / 'carr-library/packaging/hymt3-qualification/source-lock.json'
    with path.open('rb') as stream:
        raw = stream.read(MAX_SMALL + 1)
    if len(raw) > MAX_SMALL or digest(raw) != LOCK_SHA256:
        raise ValueError('The fixed Hy-MT3 source lock changed.')
    lock = decode(raw)
    if (lock['schema'] != 'res09-hymt3-public-source-lock/1'
            or lock['family'] != FAMILY or lock['model']['alias'] != FAMILY
            or lock['quality'] != 'NOT_ACCEPTED'):
        raise ValueError('The selected source lock is not this explicit unqualified family.')
    return lock, raw


def load_recipe(product, identifier):
    """Read the separately pinned recipe; keep the original model lock intact."""
    import res09_hymt3_protocol as wire
    from carr_library.audio.jobs import verified_reader
    wire.sampling_for(identifier)  # Reject unknown selectors before opening data.
    held, stream, primary, raw = None, None, None, None
    try:
        held = verified_reader(Path(product) / RECIPE_INPUT)
        stream = held.__enter__()
        raw = stream.read(MAX_SMALL + 1)
        if len(raw) > MAX_SMALL or digest(raw) != RECIPE_INPUT_SHA256:
            raise ValueError('The exact Hy-MT3 recipe input changed.')
    except BaseException as exc:
        primary = exc
    finally:
        if stream is not None:
            try:
                held.__exit__(None, None, None)
            except BaseException as exc:
                primary = retain(primary, exc, 'Recipe input reader close')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    value = decode(raw)
    expected = {'schema': 'res09-hymt3-evaluation-recipes/1', 'family': FAMILY,
        'baseline_source_lock_sha256': LOCK_SHA256, 'default_recipe': wire.BASELINE_RECIPE,
        'quality_acceptance': 'NOT_ACCEPTED', 'recipes': {
            key: {'id': key, 'label': wire.recipe_label(key), 'sampling': wire.sampling_for(key)}
            for key in wire.RECIPE_IDS}}
    if value != expected:
        raise ValueError('The recipe declarations differ from the closed fixed protocol.')
    selected = value['recipes'][identifier]
    return {'id': identifier, 'label': selected['label'],
            'sampling': wire.sampling_for(identifier),
            'default_recipe': wire.BASELINE_RECIPE,
            'baseline_source_lock_sha256': LOCK_SHA256,
            'input': {'path': RECIPE_INPUT, 'bytes': len(raw), 'sha256': digest(raw)},
            'quality_acceptance': 'NOT_ACCEPTED'}, raw


def asset_rows(lock):
    return {
        **{'models/' + name: row for name, row in lock['model']['files'].items()},
        'runtime/' + lock['runtime']['archive']['name']: lock['runtime']['archive'],
        **{'originals/' + name: row for name, row in lock['originals'].items()}}


def rehash(stream, row, cancelled):
    check_cancel(cancelled)
    stream.seek(0)
    result, count = sha256(), 0
    while True:
        check_cancel(cancelled)
        block = stream.read(min(1024**2, row['bytes'] - count + 1))
        check_cancel(cancelled)
        if not block:
            break
        count += len(block)
        if count > row['bytes']:
            raise ValueError('A retained qualification asset grew.')
        result.update(block)
    if count != row['bytes'] or result.hexdigest() != row['sha256']:
        raise ValueError('A retained qualification asset changed.')
    stream.seek(0)


@contextmanager
def _retained_inventory(root, expected, setup, *, cancelled=lambda: False):
    """Keep the exact original readers through the complete caller-owned scope."""
    held, streams, primary = ExitStack(), {}, None
    try:
        setup._inventory(root, set(expected))
        for name, row in expected.items():
            streams[name] = setup._hold(held, root / name, row, cancelled)
        check_cancel(cancelled)
        yield streams
    except BaseException as exc:
        primary = exc
    finally:
        try:
            setup._inventory(root, set(expected))
        except BaseException as exc:
            primary = retain(primary, exc, 'Final Hy-MT3 inventory')
        # Rehash the original still-held streams, not newly reopened filenames.
        for name, stream in streams.items():
            try:
                rehash(stream, expected[name], cancelled)
            except BaseException as exc:
                primary = retain(primary, exc, 'Final Hy-MT3 asset ' + name)
        try:
            held.close()
        except BaseException as exc:
            primary = retain(primary, exc, 'Hy-MT3 held-reader cleanup')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


@contextmanager
def held_inventory(root, expected, setup, *, cancelled=lambda: False):
    """Keep original external readers until native family cleanup is settled."""
    with _retained_inventory(setup._external(root), expected, setup,
                             cancelled=cancelled) as streams:
        yield streams


def bundled_originals(product, setup, lock, *, cancelled=lambda: False):
    """Retain the exact inspected metadata, pointer and notice bytes as data."""
    source = Path(product) / 'carr-library/packaging/hymt3-qualification/originals'
    result = {}
    with _retained_inventory(source, lock['originals'], setup, cancelled=cancelled) as streams:
        for name, row in lock['originals'].items():
            check_cancel(cancelled)
            raw = streams[name].read(MAX_SMALL + 1)
            if len(raw) != row['bytes'] or digest(raw) != row['sha256']:
                raise ValueError('A retained original Hy-MT3 metadata/notice file changed.')
            result[name] = raw
    admit_originals(result, lock)
    return result


def admit_originals(originals, lock):
    """Bind declared model facts to the complete original inspector receipt."""
    if set(originals) != set(lock['originals']):
        raise ValueError('The complete original metadata inventory changed.')
    for name, row in lock['originals'].items():
        raw = originals[name]
        if type(raw) is not bytes or len(raw) != row['bytes'] or digest(raw) != row['sha256']:
            raise ValueError('An original inspected file changed.')
    report = decode(originals['inspection.json'])
    if (report.get('schema') != 'resonance-hymt3-read-only-input-inspection/1'
            or report.get('status') != 'INSPECTED_NOT_EXECUTED'
            or report.get('source', {}).get('commit') != lock['inspection']['control_commit']
            or report.get('quality') != 'NOT_ACCEPTED'
            or report.get('model_download') != 'NOT_RUN'
            or report.get('model_execution') != 'NOT_RUN'
            or digest(originals['inspection.json']) != lock['inspection']['report_sha256']):
        raise ValueError('The original read-only metadata authority changed.')
    result = report['result']
    inventory = {row['path']: {'bytes': row['bytes'], 'sha256': row['sha256']}
                 for row in result['archive']['inventory']}
    if (inventory != lock['runtime']['files']
            or result['archive']['sha256'] != lock['runtime']['archive']['sha256']
            or result['archive']['bytes'] != lock['runtime']['archive']['bytes']
            or result['archive']['full_crc'] != 'PASS'
            or result['metadata']['actual_special_token_ids'] != lock['official_metadata']['inspected_special_ids']):
        raise ValueError('The inspected runtime or real token identities changed.')
    raw_special = decode(originals['hf/base/tokenizer_config.json'])['added_tokens_decoder']
    expected_special = [{'token_id': token, 'original': raw_special[str(token)]}
                        for token in range(127957, 128166)]
    if (set(raw_special) != {str(token) for token in range(127957, 128166)}
            or any(row['original'].get('special') is not True for row in expected_special)
            or result['metadata']['original_special_tokens'] != expected_special
            or result['metadata']['original_special_token_count'] != 209
            or result['metadata']['all_declared_special_tokens_retained'] is not True):
        raise ValueError('The complete209 original HF special-token declarations changed.')
    configuration = decode(originals['hf/base/config.json'])
    generation = decode(originals['hf/base/generation_config.json'])
    tokenizer = decode(originals['hf/base/tokenizer_config.json'])
    for piece, token in {**lock['official_metadata']['actual_control_ids'],
                         **lock['official_metadata']['additional_tokens']}.items():
        row = tokenizer.get('added_tokens_decoder', {}).get(str(token))
        if type(row) is not dict or row.get('content') != piece or row.get('special') is not True:
            raise ValueError('The official tokenizer identity differs from the inspected tokens.')
    if (configuration.get('model_type') != 'hunyuan_v1_dense'
            or configuration.get('architectures') != ['HunYuanDenseV1ForCausalLM']
            or configuration.get('vocab_size') != 128167
            or configuration.get('hidden_size') != 4096
            or configuration.get('num_hidden_layers') != 32
            or configuration.get('num_key_value_heads') != 8
            or configuration.get('use_qk_norm') is not True
            or configuration.get('use_cla') is not False
            or 'bos_token_id' in generation
            or generation.get('pad_token_id') != 127961
            or generation.get('eos_token_id') != [127960, 127967]
            or generation.get('top_p') != 0.8):
        raise ValueError('The fixed official model/generation metadata changed.')
    return {'configuration': configuration, 'generation': generation,
            'control_ids': dict(lock['official_metadata']['actual_control_ids']),
            'vocabulary_size': configuration['vocab_size']}

def _write_notice(path, raw):
    stream, primary = None, None
    try:
        stream = path.open('xb')
        if stream.write(raw) != len(raw):
            raise OSError('A bundled notice was not written completely.')
        stream.flush()
        os.fsync(stream.fileno())
    except BaseException as exc:
        primary = exc
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as exc:
                primary = retain(primary, exc, 'Bundled notice output cleanup')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)



def download_assets(root, setup, lock, *, product, cancelled=lambda: False):
    """Acquire only the exact model/runtime; original small metadata is committed."""
    root = setup._external(root, new=True)
    originals = bundled_originals(product, setup, lock, cancelled=cancelled)
    expected = asset_rows(lock)
    if any(not 0 < row['bytes'] <= MAX_FILE for row in expected.values()):
        raise ValueError('A fixed input exceeds the unchanged 10 GiB file allowance.')
    required = (sum(row['bytes'] for row in expected.values())
                + sum(row['bytes'] for row in lock['runtime']['files'].values()) + RESERVE)
    if shutil.disk_usage(root.parent).free < required:
        raise OSError('The fixed Hy-MT3 public inputs and reserve do not fit.')
    root.mkdir(mode=0o700)
    for name, raw in originals.items():
        check_cancel(cancelled)
        path = root / 'originals' / name
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        _write_notice(path, raw)
        if file_row(path, maximum=MAX_SMALL, cancelled=cancelled) != {
                'bytes': lock['originals'][name]['bytes'], 'sha256': lock['originals'][name]['sha256']}:
            raise ValueError('A copied original Hy-MT3 metadata file changed.')
    for name, row in expected.items():
        if name.startswith('originals/'):
            continue
        check_cancel(cancelled)
        path = root / name
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        setup._download(row, path, cancelled)
    setup._inventory(root, set(expected))
    return expected

def file_row(path, *, maximum=MAX_FILE, cancelled=lambda: False, allow_empty=False):
    path = Path(path)
    before = path.lstat()
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or getattr(before, 'st_file_attributes', 0) & 0x400
            or not (0 if allow_empty else 1) <= before.st_size <= maximum):
        raise ValueError('Qualification output is not a bounded independent plain file.')
    result, count = sha256(), 0
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino, opened.st_size) != (before.st_dev, before.st_ino, before.st_size):
            raise ValueError('Qualification output changed while opening.')
        while True:
            check_cancel(cancelled)
            block = stream.read(min(1024**2, maximum - count + 1))
            check_cancel(cancelled)
            if not block:
                break
            count += len(block)
            if count > maximum:
                raise ValueError('Qualification output grew beyond its allowance.')
            result.update(block)
        after = os.fstat(stream.fileno())
    final = path.lstat()
    identity = lambda value: (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)
    if count != before.st_size or identity(before) != identity(after) or identity(before) != identity(final):
        raise ValueError('Qualification output changed during observation.')
    return {'bytes': count, 'sha256': result.hexdigest()}
