"""Prepare the bundled OPUS models with a private Windows inference runtime.

Uses the existing local-engine publication and Piper host/native preparation.
The transferable input contains model data and attribution only. Native
supplements and runtime wheels are obtained directly on the owner's computer.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from uuid import uuid4
from types import ModuleType

from carr_library.audio.jobs import checked_directory, verified_reader
from carr_library.audio.model_manifest import LocalModelManifest, digest_file, local_path, offline_environment
from carr_library.assistant.translation_runtime import MODEL_REVISIONS, PROTOCOL, validate_runtime
from carr_library.file_publication import publish_directory_no_replace
from carr_library.installation_lease import installed_entrypoint

HERE = Path(__file__).absolute().parent
PAIRS = {
    'en-uk': ('Helsinki-NLP/opus-mt-tc-big-en-zle',
              'e68caa9a233c177a3489257b69c18cece6da97767ab2581918ce3fc3c3899416', 478977130),
    'uk-en': ('Helsinki-NLP/opus-mt-tc-big-zle-en',
              '78608083ed48db06dd4b0afdb58b1ac7e2a3648b295fac58449c131c7bf0cc2c', 477829130),
}
TOKENIZERS = {
    'en-uk': {'source.spm': '3612abfe04bf08344ba91115f0e15e228a7a15a621ea856bfd548097dbaeb43c',
              'target.spm': '22940e744b3a9fd166a04880938fb61f7dfa8ba4b5d2d3f6371a6c4ba8f3b019'},
    'uk-en': {'source.spm': 'a982dbb9362861151e36b0db1595b324cd1ce09acf46ce1f4d6d624e11c5807f',
              'target.spm': 'e69faed7f1e60eec38c64cceba35cc4fb05ec6478082f4c8a14b141fd6596e9e'},
}
CONVERTER = {'torch': '2.7.1+cpu', 'ctranslate2': '4.9.1', 'sentencepiece': '0.2.3',
             'transformers': '4.57.3', 'safetensors': '0.5.3'}
# Publisher hashes for CPython 3.11 Windows x64 wheels, independently read from
# the corresponding PyPI release-file pages. This closure contains no converter.
DEPENDENCIES = {
    'ctranslate2': ('4.9.1', '29b882c2b3e30e1a93b06b551263d8e469770ae9d6b1d02d9d5c2a998b304873'),
    'sentencepiece': ('0.2.3', 'a01e76cf49a0c1abc527c4e5fd6d3a87a3139a1d3ad2d5761567179a70805cce'),
    'numpy': ('2.3.5', 'a414504bef8945eae5f2d7cb7be2d4af77c5d1cb5e20b296c2c25b61dff2900c'),
    'PyYAML': ('6.0.3', '9f3bfb4965eb874431221a3ff3fdcddc7e74e3b07799e0e84ca4a0f867d449bf'),
}
MODEL_FILES = frozenset(('model.bin', 'config.json', 'source.spm', 'target.spm',
                         'shared_vocabulary.json', 'source_vocabulary.json',
                         'target_vocabulary.json', 'README.md'))
SOURCE_FILES = frozenset(('config.json', 'generation_config.json', 'source.spm', 'target.spm',
                         'tokenizer_config.json', 'special_tokens_map.json', 'vocab.json',
                         'README.md', 'model.safetensors'))
EVIDENCE_SUFFIXES = ('upstream-metadata.json', 'acquisition.json', 'source-before.json',
                    'source-after.json', 'converted-before.json', 'converted-after.json',
                    'conversion.json', 'model-notice.md')



REFERENCE = dict(repository='Oleksii-debug/AudioTacticalFPS', run_id=47017061630,
                 commit='b3bfffc2c986236ce2e5ed9a577e509666df6ea0')
QUALITY_FILES = tuple(pair + '-' + suffix for pair in PAIRS for suffix in EVIDENCE_SUFFIXES) + (
    'probe/runtime-evidence.json', 'probe/quality-review-en-uk.json',
    'probe/quality-review-uk-en.json', 'probe/en-uk/structured-translation.json',
    'probe/uk-en/structured-translation.json', 'independent-quality-review.md')

def _unique(items):
    value = {}
    for name, item in items:
        if name in value:
            raise ValueError('Repeated model evidence field.')
        value[name] = item
    return value


def _json(path, value):
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write('\n')


def _read(path, maximum=2 * 1024**2):
    path = local_path(path)
    if not path.is_file() or path.stat().st_nlink != 1 or path.stat().st_size > maximum:
        raise ValueError('Model evidence must be a bounded independent local file.')
    with verified_reader(path) as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError('Model evidence exceeds its size allowance.')
    return raw


def _value(path):
    return json.loads(_read(path).decode('utf-8'), object_pairs_hook=_unique,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite model evidence.')))


def plan():
    return dict(schema=1, engine='opus-mt', directions=['en-uk', 'uk-en'],
        runtime='CTranslate2 4.9.1 / SentencePiece 0.2.3 / Windows x64 / CPython 3.11',
        models={pair: dict(repository=record[0], revision=MODEL_REVISIONS[pair],
                          source_url=f'https://huggingface.co/{record[0]}/tree/{MODEL_REVISIONS[pair]}')
                for pair, record in PAIRS.items()},
        model_license='CC-BY-4.0', license_url='https://creativecommons.org/licenses/by/4.0/',
        modifications='Converted to CTranslate2 int8 with the recorded converter profile.',
        scope='Private local runtime; optional registration only with explicit --library.',
        downloads='Explicit --download --accept-licenses or interactive YES only.')


def _outside_installation(value):
    candidate = Path(value)
    if not candidate.is_absolute() or '..' in candidate.parts:
        raise ValueError('Choose an absolute new local runtime folder.')
    output = local_path(candidate, must_exist=False)
    installation = HERE.parent.parent if HERE.name == 'translation-setup' and HERE.parent.name == 'tools' else HERE.parent
    installation = local_path(installation)
    if output.is_relative_to(installation) or installation.is_relative_to(output):
        raise ValueError('Keep the translation runtime outside the application installation.')
    if os.path.lexists(output):
        raise FileExistsError('The selected translation runtime folder already exists.')
    return output


def _bundle_snapshot():
    if not (HERE.name == 'translation-setup' and HERE.parent.name == 'tools'):
        return None
    root = local_path(HERE.parent.parent)
    raw = _read(root / 'bundle-manifest.json', 8 * 1024**2)
    manifest = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    if type(manifest) is not dict or type(manifest.get('files')) is not dict:
        raise ValueError('The installed bundle has no sealed setup inventory.')
    files = manifest['files']
    installer_raw = _read(root / 'install_windows.py', 512 * 1024)
    if hashlib.sha256(installer_raw).hexdigest() != files.get('install_windows.py'):
        raise ValueError('The installed verifier differs from the sealed bundle.')
    # Same admitted-byte verifier idiom as the existing owner setup. Never
    # import an arbitrary model directory or reopen code through a loader.
    installer = ModuleType('resonance_translation_bundle_verifier')
    installer.__file__ = str(root / 'install_windows.py')
    exec(compile(installer_raw, installer.__file__, 'exec'), installer.__dict__)
    installer.verify(root, manifest_bytes=raw)
    if _read(root / 'bundle-manifest.json', 8 * 1024**2) != raw:
        raise ValueError('The installed bundle manifest changed during setup admission.')
    own = 'tools/translation-setup/setup_local_translation.py'
    support = 'tools/piper-setup/setup_local_piper.py'
    for name in (own, support, 'tools/piper-setup/prepare_native_runtime.py'):
        if hashlib.sha256(_read(root / name, 512 * 1024)).hexdigest() != files.get(name):
            raise ValueError('An installed local-engine setup helper is not sealed.')
    support_raw = _read(root / support, 512 * 1024)
    if hashlib.sha256(support_raw).hexdigest() != files[support]:
        raise ValueError('The shared host preparer changed during admission.')
    native_name = 'tools/piper-setup/prepare_native_runtime.py'
    native_raw = _read(root / native_name, 512 * 1024)
    if hashlib.sha256(native_raw).hexdigest() != files[native_name]:
        raise ValueError('The native preparer changed during admission.')
    native_snapshot = dict(raw=native_raw, path=str(root / native_name), sha256=files[native_name])
    return dict(root=root, raw=raw, manifest=manifest, installer=installer,
                support=support_raw, native=native_snapshot)


def _same_bundle(snapshot):
    if snapshot is None:
        return
    root, raw, installer = snapshot['root'], snapshot['raw'], snapshot['installer']
    if _read(root / 'bundle-manifest.json', 8 * 1024**2) != raw:
        raise ValueError('The installed bundle changed during translation setup.')
    installer.verify(root, manifest_bytes=raw)
    if _read(root / 'bundle-manifest.json', 8 * 1024**2) != raw:
        raise ValueError('The installed bundle manifest changed during recheck.')


def _support(snapshot=None):
    path = (HERE.parent / 'piper-setup/setup_local_piper.py'
            if HERE.name == 'translation-setup' and HERE.parent.name == 'tools'
            else HERE / 'setup_local_piper.py')
    path = local_path(path)
    raw = snapshot['support'] if snapshot is not None else _read(path, 512 * 1024)
    module = ModuleType('resonance_local_engine_host_setup')
    module.__file__ = str(path)
    exec(compile(raw, module.__file__, 'exec'), module.__dict__)
    if snapshot is not None and _read(path, 512 * 1024) != raw:
        raise ValueError('The admitted host preparer changed while loading.')
    return module


def inspect_inputs(models, evidence):
    """Admit the diagnostic's existing inventories and public attribution."""
    models, evidence = local_path(models), local_path(evidence)
    if not models.is_dir() or not evidence.is_dir():
        raise ValueError('Choose the bundled converted models and their evidence directories.')
    admitted = {}
    for pair, (repository, weights_hash, weights_size) in PAIRS.items():
        root = local_path(models / pair)
        if not root.is_dir():
            raise ValueError('A bundled translation direction is missing.')
        acquisition = _value(evidence / (pair + '-acquisition.json'))
        conversion = _value(evidence / (pair + '-conversion.json'))
        before = _value(evidence / (pair + '-source-before.json'))
        after = _value(evidence / (pair + '-source-after.json'))
        converted = _value(evidence / (pair + '-converted-before.json'))
        observed = _value(evidence / (pair + '-converted-after.json'))
        if (acquisition.get('repository') != repository
                or acquisition.get('revision') != MODEL_REVISIONS[pair]
                or acquisition.get('declared_license') != 'cc-by-4.0'
                or conversion != dict(source_revision=MODEL_REVISIONS[pair], packages=CONVERTER,
                    quantization='int8', trust_remote_code=False, source_unchanged=True)):
            raise ValueError('The bundled model provenance differs from the reviewed upstream/converter.')
        if (type(before) is not dict or set(before) != SOURCE_FILES or before != after
                or before['model.safetensors'] != dict(size=weights_size, sha256=weights_hash)):
            raise ValueError('The source weights or before/after inventories differ.')
        if any(type(record) is not dict or set(record) != {'size', 'sha256'}
               or type(record['size']) is not int or record['size'] <= 0
               or type(record['sha256']) is not str or not re.fullmatch('[0-9a-f]{64}', record['sha256'])
               for record in before.values()):
            raise ValueError('The source model inventory has an invalid entry.')
        if any(before[name].get('sha256') != expected for name, expected in TOKENIZERS[pair].items()):
            raise ValueError('The source tokenizers differ from their reviewed SHA-256 pins.')
        entries = acquisition.get('files')
        if (type(entries) is not list or len(entries) != len(SOURCE_FILES)
                or any(type(entry) is not dict for entry in entries)
                or {entry.get('path') for entry in entries} != SOURCE_FILES):
            raise ValueError('The source acquisition record is incomplete.')
        for entry in entries:
            name = entry['path']
            if (before[name] != dict(size=entry.get('size'), sha256=entry.get('sha256'))
                    or entry.get('source_url') !=
                    f'https://huggingface.co/{repository}/resolve/{MODEL_REVISIONS[pair]}/{name}'):
                raise ValueError('A source acquisition record differs from its inventory.')
        metadata_raw = _read(evidence / (pair + '-upstream-metadata.json'))
        if hashlib.sha256(metadata_raw).hexdigest() != acquisition.get('metadata_sha256'):
            raise ValueError('The retained upstream metadata changed.')
        metadata = json.loads(metadata_raw.decode('utf-8'), object_pairs_hook=_unique)
        if (metadata.get('sha') != MODEL_REVISIONS[pair] or metadata.get('id') != repository
                or metadata.get('cardData', {}).get('license') != 'cc-by-4.0'):
            raise ValueError('The retained model attribution differs from the pinned upstream.')
        if (type(converted) is not dict or converted != observed
                or not set(converted) <= MODEL_FILES
                or not {'model.bin', 'config.json', 'source.spm', 'target.spm', 'README.md'} <= set(converted)):
            raise ValueError('The converted model inventory is incomplete or changed after inference.')
        shared = 'shared_vocabulary.json' in converted
        paired = {'source_vocabulary.json', 'target_vocabulary.json'} <= set(converted)
        if (shared == paired or shared and
                bool({'source_vocabulary.json', 'target_vocabulary.json'} & set(converted))):
            raise ValueError('The converted vocabulary identity is ambiguous.')
        if set(path.name for path in root.iterdir()) != set(converted):
            raise ValueError('The converted model contains an unexpected or missing entry.')
        total = 0
        for name, record in converted.items():
            if (type(record) is not dict or set(record) != {'size', 'sha256'}
                    or type(record['size']) is not int or not 0 < record['size'] <= 512 * 1024**2
                    or type(record['sha256']) is not str or not re.fullmatch('[0-9a-f]{64}', record['sha256'])):
                raise ValueError('A converted model inventory entry is invalid.')
            item = local_path(root / name)
            total += record['size']
            if (not item.is_file() or item.stat().st_nlink != 1 or item.stat().st_size != record['size']
                    or digest_file(item, max_bytes=record['size']) != record['sha256']):
                raise ValueError('A converted model file changed.')
        if total > 1024**3:
            raise ValueError('The converted direction exceeds its size allowance.')
        for name in ('source.spm', 'target.spm', 'README.md'):
            if converted[name] != before[name]:
                raise ValueError('The converted tokenizer or attribution differs from its source.')
        notice = _read(evidence / (pair + '-model-notice.md'))
        if (len(notice) != before['README.md']['size']
                or hashlib.sha256(notice).hexdigest() != before['README.md']['sha256']):
            raise ValueError('The retained upstream model notice changed.')
        admitted[pair] = converted
    return admitted



def inspect_quality_review(evidence, *, expected_review=None):
    """Require an explicit independent verdict bound to the frozen actual run."""
    evidence = local_path(evidence)
    raw = _read(evidence / 'quality-review.json')
    if expected_review is not None and raw != _read(expected_review):
        raise ValueError('The bundled translation review differs from the source-approved receipt.')
    review = _value(evidence / 'quality-review.json')
    if (type(review) is not dict or review.get('schema') != 'res09-opus-quality-acceptance/1'
            or review.get('verdict') != 'ACCEPTED' or review.get('reference') != REFERENCE
            or review.get('model_revisions') != MODEL_REVISIONS):
        raise ValueError('Bundled translation requires the independent ACCEPTED review of the frozen actual model run.')
    directions = review.get('directions')
    if (type(directions) is not dict or set(directions) != set(PAIRS)
            or any(row != dict(cases_reviewed=32, notes_reviewed=True,
                               long_document_reviewed=True, verdict='ACCEPTED')
                   for row in directions.values())):
        raise ValueError('The independent review must cover both complete 32-case sets, notes and long documents.')
    files = review.get('files')
    if type(files) is not dict or set(files) != set(QUALITY_FILES):
        raise ValueError('The independent review lacks its exact original output/evidence identities.')
    for name, expected in files.items():
        raw = _read(evidence / name)
        if (type(expected) is not dict or set(expected) != {'size', 'sha256'}
                or type(expected.get('size')) is not int
                or expected != dict(size=len(raw), sha256=hashlib.sha256(raw).hexdigest())):
            raise ValueError('A reviewed translation output or provenance file changed: ' + name)
    probe = _value(evidence / 'probe/runtime-evidence.json')
    if (probe.get('schema') != 'res09-local-runtime-probe/1'
            or probe.get('status') != 'APPLICATION_PATH_PASS'
            or {row.get('direction') for row in probe.get('directions', [])} != set(PAIRS)):
        raise ValueError('The accepted model review lacks the complete frozen application path.')
    for pair in PAIRS:
        quality = _value(evidence / ('probe/quality-review-' + pair + '.json'))
        cases = quality.get('cases', [])
        if (quality.get('schema') != 'res09-quality-review/1' or quality.get('direction') != pair
                or [row.get('id') for row in cases] != [f'Q{index:03d}' for index in range(1, 33)]):
            raise ValueError('The original reviewed case inventory changed.')
    return review


def inspect_qualified_inputs(models, evidence, *, expected_review=None):
    """Default delivery joins reviewed output identity to reproduced model data."""
    inputs = inspect_inputs(models, evidence)
    review = inspect_quality_review(evidence, expected_review=expected_review)
    reproduction = _value(Path(evidence) / 'reproduction.json')
    inventory_names = tuple(pair + '-' + suffix for pair in PAIRS for suffix in
                            ('source-before.json', 'source-after.json',
                             'converted-before.json', 'converted-after.json'))
    if (reproduction.get('schema') != 'res09-opus-data-reproduction/1'
            or reproduction.get('reference') != REFERENCE
            or reproduction.get('converter_packages') != CONVERTER
            or reproduction.get('original_evidence') != review['files']
            or reproduction.get('inventories') != {
                name: _value(Path(evidence) / name) for name in inventory_names}
            or type(reproduction.get('producer_commit')) is not str
            or not re.fullmatch('[0-9a-f]{40}', reproduction['producer_commit'])):
        raise ValueError('The bundled models lack the exact frozen-run reproduction join.')
    return inputs


def copy_inputs(models, evidence, destination):
    """Copy only model data plus the already reviewed conversion evidence."""
    admitted = inspect_inputs(models, evidence)
    qualified = (Path(evidence) / 'quality-review.json').is_file()
    if qualified:
        inspect_qualified_inputs(models, evidence)
    models, evidence = local_path(models), local_path(evidence)
    destination = local_path(destination, must_exist=False)
    if any(destination.is_relative_to(source) or source.is_relative_to(destination)
           for source in (models, evidence)):
        raise ValueError('Keep the copied model package separate from its source inputs.')
    destination.mkdir()
    (destination / 'models').mkdir()
    (destination / 'evidence').mkdir()
    for pair, inventory in admitted.items():
        target = destination / 'models' / pair
        target.mkdir()
        for name, record in inventory.items():
            with verified_reader(local_path(Path(models) / pair / name)) as source, (target / name).open('xb') as output:
                shutil.copyfileobj(source, output, length=1024 * 1024)
                output.flush()
                os.fsync(output.fileno())
            if (target / name).stat().st_size != record['size'] or digest_file(target / name) != record['sha256']:
                raise ValueError('A model input changed while copying.')
        for suffix in EVIDENCE_SUFFIXES:
            name = pair + '-' + suffix
            with (destination / 'evidence' / name).open('xb') as output:
                output.write(_read(Path(evidence) / name))
    if qualified:
        extra = set(QUALITY_FILES) - {pair + '-' + suffix for pair in PAIRS for suffix in EVIDENCE_SUFFIXES}
        for name in sorted(extra | {'quality-review.json', 'reproduction.json'}):
            target = destination / 'evidence' / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as output:
                output.write(_read(evidence / name))
        copied = inspect_qualified_inputs(destination / 'models', destination / 'evidence',
                                          expected_review=evidence / 'quality-review.json')
    else:
        copied = inspect_inputs(destination / 'models', destination / 'evidence')
    if copied != admitted:
        raise ValueError('Copied translation input identity differs.')
    return admitted


def prepare(output, *, models, evidence, port=18509):
    if sys.platform != 'win32' or struct.calcsize('P') != 8 or sys.version_info[:2] != (3, 11):
        raise ValueError('This pinned translation runtime requires Windows x64 and CPython 3.11.')
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError('Choose an unprivileged local translation port.')
    output = _outside_installation(output)
    # Complete model admission happens before any native download or subprocess.
    bundle_snapshot = _bundle_snapshot()
    bundled = (local_path(models) == local_path(HERE / 'opus/models', must_exist=False)
               and local_path(evidence) == local_path(HERE / 'opus/evidence', must_exist=False))
    inputs = (inspect_qualified_inputs(models, evidence) if bundled
              else inspect_inputs(models, evidence))
    output.parent.mkdir(parents=True, exist_ok=True)
    checked_directory(output.parent)
    if shutil.disk_usage(output.parent).free < 2 * 1024**3:
        raise OSError('The translation runtime preparation needs 2 GiB free working space.')
    support = _support(bundle_snapshot)
    environment = offline_environment()
    for name in tuple(environment):
        if name.upper() == 'HIP_PATH' or name.upper().startswith(('PYTHON', 'LD_', 'DYLD_')):
            environment.pop(name)
    environment['PYTHONDONTWRITEBYTECODE'] = '1'
    with tempfile.TemporaryDirectory(prefix='.opus-prepare-', dir=output.parent) as scratch:
        scratch = Path(scratch)
        stage, host, controller_sha = support.prepare_python_runtime(
            scratch, environment,
            native_snapshot=bundle_snapshot['native'] if bundle_snapshot is not None else None)
        requirements = scratch / 'translation-runtime.lock'
        requirements.write_text('\n'.join(
            f'{name}=={version} --hash=sha256:{checksum}' for name, (version, checksum) in DEPENDENCIES.items()
        ) + '\n', encoding='ascii')
        subprocess.run([sys.executable, '-I', '-B', '-m', 'pip', '--isolated', 'install',
            '--index-url', 'https://pypi.org/simple', '--only-binary=:all:', '--no-deps',
            '--require-hashes', '--no-compile', '--target', str(stage / 'Lib'),
            '-r', str(requirements), '--report', str(scratch / 'pip-install.json')],
            check=True, timeout=900, env=environment)
        copied = copy_inputs(models, evidence, stage / 'opus')
        if copied != inputs:
            raise ValueError('Translation input changed during private runtime preparation.')
        _same_bundle(bundle_snapshot)
        checks = (
            'import importlib.metadata as m,importlib.util,json,pathlib,sys; '
            'names=("ctranslate2","sentencepiece","numpy","PyYAML"); '
            'print(json.dumps({n:m.version(n) for n in names})); '
            'import ctranslate2,sentencepiece,numpy,yaml; '
            'root=pathlib.Path(sys.executable).parent; '
            'assert all(pathlib.Path(x.__file__).resolve().is_relative_to(root) '
            'for x in (ctranslate2,sentencepiece,numpy,yaml)); '
            'assert "int8" in ctranslate2.get_supported_compute_types("cpu"); '
            'assert importlib.util.find_spec("torch") is None; '
            'assert importlib.util.find_spec("transformers") is None'
        )
        versions = json.loads(subprocess.check_output(
            [str(stage / 'python.exe'), '-I', '-S', '-B', '-c', checks],
            cwd=stage, env=environment, timeout=60, text=True))
        if versions != {name: value[0] for name, value in DEPENDENCIES.items()}:
            raise ValueError('The private translation runtime resolved unexpected distributions.')
        provenance = dict(**plan(), dependencies=versions,
            dependency_wheel_sha256={name: pin[1] for name, pin in DEPENDENCIES.items()},
            python_archive_sha256=host['archive_sha256'],
            native_source_lock_sha256=digest_file(support.HERE / 'native-runtime/source-lock.json'),
            setup_controller=dict(name='zstandard', version='0.25.0', wheel_sha256=controller_sha),
            converted_files=copied, converter_packages=CONVERTER,
            converter_options=dict(load_as_float16=True, quantization='int8', trust_remote_code=False,
                                   copy_files=['source.spm', 'target.spm', 'README.md']))
        _json(stage / 'setup-provenance.json', provenance)
        shutil.copyfile(requirements, stage / 'translation-runtime.lock')
        shutil.copyfile(scratch / 'pip-install.json', stage / 'runtime-install-report.json')
        attribution = ('OPUS-MT English / Ukrainian translation models\n'
            'Original model authors and attribution: Helsinki-NLP / OPUS-MT, as recorded in each README.md.\n'
            'Models: CC-BY-4.0, https://creativecommons.org/licenses/by/4.0/\n'
            'Changes: converted to CTranslate2 int8; original weights are not modified in place.\n'
            'Each direction retains the upstream README, exact repository/revision, source inventory, '
            'converter profile, and converted before/after inventory under opus/evidence.\n'
            'Runtime distributions retain their own original license files and notices.\n')
        (stage / 'TRANSLATION_NOTICES.txt').write_text(attribution, encoding='utf-8')
        revision = hashlib.sha256(json.dumps(copied, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        inventory = {path.relative_to(stage).as_posix(): digest_file(path)
                     for path in sorted(stage.rglob('*')) if path.is_file()}
        manifest = stage / 'opus-manifest.json'
        _json(manifest, dict(schema_version=1, engine='opus-mt',
            model_id='Helsinki-NLP OPUS-MT English-Ukrainian CPU int8', revision=revision,
            license='OPUS-MT models CC-BY-4.0; included interpreter and runtime notices',
            license_accepted=True, trusted_weights=True, personal_noncommercial=False, files=inventory,
            settings=dict(protocol=PROTOCOL, interpreter='python.exe',
                en_uk='opus/models/en-uk', uk_en='opus/models/uk-en', port=port, revisions=MODEL_REVISIONS)))
        reviewed = LocalModelManifest.load(manifest, engine='opus-mt')
        reviewed.verify(require_complete=True, require_unlinked=True)
        validate_runtime(reviewed)
        _same_bundle(bundle_snapshot)
        publish_directory_no_replace(stage, output)
    chosen = output / 'opus-manifest.json'
    reviewed = LocalModelManifest.load(chosen, engine='opus-mt')
    reviewed.verify(require_complete=True, require_unlinked=True)
    validate_runtime(reviewed)
    return dict(status='PREPARED', manifest=str(chosen), manifest_sha256=reviewed.manifest_sha256,
                next_step='Choose this manifest in Local engine profiles and save the reviewed registration.')


@installed_entrypoint
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--models', type=Path, default=HERE / 'opus/models')
    parser.add_argument('--evidence', type=Path, default=HERE / 'opus/evidence')
    parser.add_argument('--port', type=int, default=18509)
    parser.add_argument('--library', type=Path, help='Explicitly register the prepared engine in this library.')
    consent = parser.add_mutually_exclusive_group()
    consent.add_argument('--interactive', action='store_true')
    consent.add_argument('--download', action='store_true')
    parser.add_argument('--accept-licenses', action='store_true')
    args = parser.parse_args(argv)
    if not args.download and not args.interactive:
        print(json.dumps(plan(), ensure_ascii=False, indent=2))
        return 0
    if args.download and not args.accept_licenses:
        parser.error('Review the included model/runtime notices and pass --accept-licenses.')
    try:
        if args.output is None:
            base = os.environ.get('LOCALAPPDATA')
            if not base:
                parser.error('LOCALAPPDATA is unavailable; choose --output.')
            stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
            args.output = Path(base) / 'Resonance/runtimes' / ('opus-en-uk-' + stamp + '-' + uuid4().hex[:8])
        args.output = _outside_installation(args.output)
        if args.library is not None:
            args.library = local_path(args.library)
            if not args.library.is_dir():
                raise ValueError('Choose an existing local library directory for registration.')
            if args.output.is_relative_to(args.library) or args.library.is_relative_to(args.output):
                raise ValueError('Keep the private translation runtime outside the selected library.')
        if args.interactive:
            print('Resonance: установлення локального перекладу між англійською та українською.')
            print('Моделі OPUS-MT: CC-BY-4.0. Посилання: ' + plan()['license_url'])
            print('Оригінальні картки моделей і ліцензії збережено разом із перекладачем.')
            print('Потрібні інтернет для встановлення рушія та 2 ГіБ вільного місця.')
            print('Переклад після встановлення працює локально.')
            print('Нова папка: ' + str(args.output))
            if args.library is not None:
                print('Профіль буде зареєстровано у вибраній бібліотеці: ' + str(args.library))
            if input('Введіть YES, щоб прийняти зазначені ліцензії та встановити перекладач: ').strip() != 'YES':
                print('Скасовано до завантаження.')
                return 0
        result = prepare(args.output, models=args.models, evidence=args.evidence, port=args.port)
        if args.library is not None:
            from carr_library.runtime_settings import EngineProfileStore
            try:
                registration = EngineProfileStore(args.library).register(
                    Path(result['manifest']), name='Англійська ↔ українська, OPUS-MT',
                    expected_sha256=result['manifest_sha256'])
            except (Exception, KeyboardInterrupt) as error:
                result['registration_status'] = 'CANCELLED' if isinstance(error, KeyboardInterrupt) else 'FAILED'
                result['registration_error'] = type(error).__name__ + ': ' + str(error)
                print(json.dumps(result, ensure_ascii=False, indent=2))
                print('Перекладач підготовлено, але реєстрацію не завершено. '
                      'Збережіть показаний маніфест і перевірте його у Профілях локальних рушіїв.',
                      file=sys.stderr)
                return 130 if isinstance(error, KeyboardInterrupt) else 1
            result['profile_id'] = registration.id
            result['next_step'] = 'Open the translation dialog and select the prepared English-Ukrainian profile.'
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.interactive:
            print('Перекладач підготовлено.')
            if args.library is None:
                print('У Resonance відкрийте Інструменти → Профілі локальних рушіїв.')
                print('Виберіть і перевірте цей маніфест, потім збережіть перевірену реєстрацію:')
                print(result['manifest'])
            else:
                print('Відкрийте вікно перекладу та виберіть профіль Англійська ↔ українська, OPUS-MT.')
        return 0
    except EOFError:
        print('Скасовано: підтвердження не отримано.')
        return 0
    except KeyboardInterrupt:
        print('\nУстановлення перекладача перервано.', file=sys.stderr)
        return 130
    except Exception as error:
        print('Не вдалося підготувати перекладач: ' + type(error).__name__ + ': ' + str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
