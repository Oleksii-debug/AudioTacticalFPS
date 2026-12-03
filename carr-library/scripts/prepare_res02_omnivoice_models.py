#!/usr/bin/env python3
"""Prepare only the two fixed public OmniVoice Q4_K_M model files.

Selection is explicit and limited to personal, noncommercial qualification.
This helper never downloads a DLL, executes a model, registers a voice profile,
or treats a saved receipt as authority for any executable/runtime.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
PRODUCT_COMMIT = '151c05e14ad5a0a75da7a3286c5ba9804e9cb3e1'
PRODUCT_TREE = '8c323afbca5249e9065c9db45b605db93c450c3b'
PRODUCT_SOURCE = '40a55a68e9c79778dbc0ba639e64a004b87e3378'
REPOSITORY = 'Serveurperso/OmniVoice-GGUF'
REVISION = '361609388ae572a820d085185bbbe2a2aac4b30e'
MODELS = (
    ('base', 'omnivoice-base-Q4_K_M.gguf', 407485216,
     '4836ba5affcb83c04d08b3e96b6e48ac839947ee3864188739807b68e0e159c6'),
    ('tokenizer', 'omnivoice-tokenizer-Q4_K_M.gguf', 252474112,
     '988fc32bc699bce361c44e9af8383be9811960441f293eb5ab4ec6bf6386378d'),
)
MAX_SECONDS = 3600
STAGE_PREFIX = '.res02-public-omnivoice-models-'


def model_rows():
    return {role: dict(name=name, bytes=size, sha256=checksum,
                       url=f'https://huggingface.co/{REPOSITORY}/resolve/{REVISION}/{name}')
            for role, name, size, checksum in MODELS}


def plan():
    """Inert fixed selection: no source import, network request or directory."""
    return dict(schema=1, status='PLAN_ONLY', repository=REPOSITORY, revision=REVISION,
                files=model_rows(), download_bytes=sum(row[2] for row in MODELS),
                selection='explicit-personal-noncommercial-public-download',
                model_inference='NOT_RUN', dll_admission=False, profile_registration=False)


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError('Cannot load the exact source helper.')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _control_helpers():
    producer = _load(HERE / 'prepare_res02_omnivoice_cpu.py', '_res02_model_producer')
    reader = _load(HERE / 'res02_omnivoice_reader_probe.py', '_res02_model_reader')
    return producer, reader


def _admit(product, control_commit):
    """Admit the fixed product before importing its existing setup primitives.

    Already loaded product modules are allowed only when the existing reader
    origin checker binds every file/namespace to the same exact checkout.
    """
    producer, reader = _control_helpers()
    if (producer.PRODUCT_COMMIT, producer.PRODUCT_TREE, producer.PRODUCT_SOURCE) != (
            PRODUCT_COMMIT, PRODUCT_TREE, PRODUCT_SOURCE):
        raise ValueError('The producer and model helper select different product source.')
    control, product, identity = producer.source_admission(Path(product), control_commit)
    if control != HERE.parents[1]:
        raise ValueError('The admitted control is not this helper checkout.')
    reader.loaded_origins(product)
    paths = [str(product / 'carr-library/src'), str(product / 'carr-library')]
    sys.path[:0] = [path for path in paths if path not in sys.path]
    setup_path = product / 'carr-library/packaging/setup_local_model.py'
    setup_hash = reader.checked_source(product, setup_path)
    setup = _load(setup_path, '_res02_exact_product_model_setup')
    origins = reader.loaded_origins(product)
    helper_hashes = {
        path.relative_to(control).as_posix(): reader.checked_source(control, path)
        for path in (Path(__file__).resolve(), HERE / 'prepare_res02_omnivoice_cpu.py',
                     HERE / 'res02_omnivoice_reader_probe.py',
                     HERE / 'res02_omnivoice_cpu_pe.py', HERE / 'res02_omnivoice_cpu_abi.py')
    }
    source = dict(product_commit=PRODUCT_COMMIT, product_tree=PRODUCT_TREE,
                  product_source=PRODUCT_SOURCE, control_commit=control_commit,
                  control_tree=identity['control']['tree'],
                  setup_sha256=setup_hash, control_helpers=helper_hashes,
                  application_installed=False, loaded_origins=origins)
    return SimpleNamespace(producer=producer, reader=reader, setup=setup,
                           control=control, product=product, identity=identity, source=source)


def _readmit(admitted):
    control, product, identity = admitted.producer.source_admission(
        admitted.product, admitted.source['control_commit'])
    if (control != admitted.control or product != admitted.product
            or identity != admitted.identity):
        raise ValueError('Executable source changed during model acquisition/use.')
    setup_hash = admitted.reader.checked_source(
        product, product / 'carr-library/packaging/setup_local_model.py')
    if setup_hash != admitted.source['setup_sha256']:
        raise ValueError('The admitted setup helper changed during model use.')
    origins = admitted.reader.loaded_origins(product)
    return dict(admitted.source, loaded_origins=origins)


def _budget(seconds, cancelled):
    if (type(seconds) not in (int, float) or not math.isfinite(seconds)
            or not 0 < seconds <= MAX_SECONDS or not callable(cancelled)):
        raise ValueError('Choose a finite model-operation allowance of at most one hour.')
    deadline = time.monotonic() + seconds

    def stopped():
        if cancelled():
            raise InterruptedError('The selected public model operation was cancelled.')
        if time.monotonic() >= deadline:
            raise TimeoutError('The selected public model operation exceeded its deadline.')
        return False

    stopped()
    return stopped


def _retain(first, error, label):
    if first is None:
        return error
    try:
        first.add_note(label + ': ' + repr(error))
    except BaseException:
        pass
    return first


def _external(admitted, value, *, new=False):
    raw = Path(value)
    if not raw.is_absolute() or '..' in raw.parts:
        raise ValueError('Choose an absolute external directory without parent traversal.')
    path = admitted.setup._external(raw, new=new)
    if any(path.is_relative_to(root) or root.is_relative_to(path)
           for root in (admitted.product, admitted.control)):
        raise ValueError('Model files must be outside the product and control checkouts.')
    admitted.setup.checked_directory(path.parent if new else path)
    if any((parent / '.git').exists() for parent in (path.parent, *path.parent.parents)):
        raise ValueError('Model files must be outside Git worktrees.')
    return path


def _inventory(setup, root, rows):
    expected = {row['name'] for row in rows.values()}
    setup._inventory(root, expected)
    if {path.name for path in root.iterdir()} != expected:
        raise ValueError('The model folder must contain exactly the two flat GGUF files.')


def _held_snapshot(setup, held, root, rows, stopped):
    _inventory(setup, root, rows)
    result = {}
    for role, row in rows.items():
        stream = setup._hold(held, root / row['name'], row, stopped)
        # _hold verifies the actual complete hash and byte count while retaining
        # the original verified_reader; these observations authorize data only.
        result[role] = dict(name=row['name'], bytes=os.fstat(stream.fileno()).st_size,
                            sha256=row['sha256'])
    _inventory(setup, root, rows)
    return result


@contextmanager
def _verified_at(admitted, root, stopped):
    rows, held = model_rows(), ExitStack()
    first, entered, record = None, False, None
    try:
        stopped()
        before = _held_snapshot(admitted.setup, held, root, rows, stopped)
        record = dict(schema=1, status='HELD', repository=REPOSITORY, revision=REVISION,
                      paths={role: str(root / row['name']) for role, row in rows.items()},
                      before=before, after=None, source_before=admitted.source,
                      source_after=None, model_inference='NOT_RUN',
                      dll_admission=False, profile_registration=False)
        entered = True
        yield record
    except BaseException as error:
        first = error
    finally:
        if entered:
            try:
                stopped()
                record['after'] = _held_snapshot(admitted.setup, held, root, rows, stopped)
                if record['after'] != record['before']:
                    raise ValueError('Model observations changed during the held operation.')
            except BaseException as error:
                first = _retain(first, error, 'Model post-verification also failed')
            try:
                record['source_after'] = _readmit(admitted)
            except BaseException as error:
                first = _retain(first, error, 'Source post-verification also failed')
        try:
            # close() runs every verified_reader exit, including its retained
            # file-identity check, even when the caller or another check failed.
            held.close()
        except BaseException as error:
            first = _retain(first, error, 'Held model cleanup also failed')
        if entered:
            try:
                stopped()
            except BaseException as error:
                first = _retain(first, error, 'Final model cancellation/deadline check also failed')
    if first is not None:
        if record is not None:
            record['status'] = 'FAILED'
        raise first
    record['status'] = 'VERIFIED'


@contextmanager
def verified_models(directory, *, product, control_commit, seconds=1800,
                    cancelled=lambda: False):
    """Hold the two fixed data files before/after one caller-owned operation.

    This performs no download and consumes no receipt. The caller must retain
    this context until its separately admitted native worker is fully settled.
    A successful context exit changes the yielded evidence status to VERIFIED.
    """
    stopped = _budget(seconds, cancelled)
    admitted = _admit(product, control_commit)
    stopped()
    root = _external(admitted, directory)
    with _verified_at(admitted, root, stopped) as record:
        yield record


def _remove_stage(stage, identity, setup):
    info = stage.lstat()
    if (info.st_dev, info.st_ino) != identity:
        raise RuntimeError('Owned model staging identity changed; cleanup was refused.')
    setup.checked_directory(stage)
    shutil.rmtree(stage)


def prepare(output, *, product, control_commit,
            accept_personal_noncommercial_public=False, seconds=1800,
            cancelled=lambda: False):
    """Acquire one explicit fixed pair and atomically publish a new directory."""
    if accept_personal_noncommercial_public is not True:
        raise ValueError('Explicit personal/noncommercial public-model download selection is required.')
    stopped = _budget(seconds, cancelled)
    admitted = _admit(product, control_commit)
    stopped()
    destination = _external(admitted, output, new=True)
    rows = model_rows()
    if shutil.disk_usage(destination.parent).free < sum(
            row['bytes'] for row in rows.values()) + admitted.setup.RESERVE:
        raise OSError('The selected public model pair exceeds the available staging space.')
    stage = Path(tempfile.mkdtemp(prefix=STAGE_PREFIX, dir=destination.parent)).resolve(strict=True)
    info = stage.lstat()
    identity = (info.st_dev, info.st_ino)
    first, published = None, False
    try:
        for row in rows.values():
            stopped()
            # Reuse the admitted product's HTTPS host/redirect, byte/hash,
            # free-space and 30-second socket bounds; no second downloader.
            admitted.setup._download(row, stage / row['name'], stopped)
        with _verified_at(admitted, stage, stopped) as record:
            pass
        stopped()
        admitted.setup.publish_directory_no_replace(stage, destination)
        published = True
    except BaseException as error:
        first = error
    finally:
        if not published:
            try:
                _remove_stage(stage, identity, admitted.setup)
            except BaseException as error:
                first = _retain(first, error, 'Owned model staging cleanup also failed')
    if first is not None:
        raise first
    # Atomic publication is the last filesystem operation. A failed/cancelled
    # preparation never publishes a partial pair or replaces another directory.
    return dict(record, status='PREPARED', directory=str(destination),
                paths={role: str(destination / row['name']) for role, row in rows.items()},
                selection='explicit-personal-noncommercial-public-download')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--download', action='store_true')
    action.add_argument('--verify', action='store_true')
    parser.add_argument('--product', type=Path)
    parser.add_argument('--control-commit')
    parser.add_argument('--directory', type=Path)
    parser.add_argument('--accept-personal-noncommercial-public', action='store_true')
    parser.add_argument('--seconds', type=float, default=1800)
    args = parser.parse_args(argv)
    if not (args.download or args.verify):
        print(json.dumps(plan(), ensure_ascii=True, indent=2, allow_nan=False))
        return 0
    if args.product is None or args.control_commit is None or args.directory is None:
        parser.error('--product, --control-commit and --directory are required for the selected action.')
    try:
        options = dict(product=args.product, control_commit=args.control_commit, seconds=args.seconds)
        if args.download:
            result = prepare(args.directory, **options,
                accept_personal_noncommercial_public=args.accept_personal_noncommercial_public)
        else:
            with verified_models(args.directory, **options) as result:
                pass
        print(json.dumps(result, ensure_ascii=True, indent=2, allow_nan=False))
        return 0
    except (KeyboardInterrupt, InterruptedError):
        print('The selected public model operation was cancelled.', file=sys.stderr)
        return 130
    except Exception as error:
        print(type(error).__name__ + ': ' + str(error), file=sys.stderr)
        for note in getattr(error, '__notes__', ()):
            print(note, file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
