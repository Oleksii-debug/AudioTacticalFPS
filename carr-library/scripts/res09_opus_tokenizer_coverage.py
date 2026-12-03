"""Frozen RES-09 tokenizer diagnostics; no neural translation or quality verdict.

The unchanged application probe runs with an explicitly synthetic identity
transport. Its receipts, exports and review sheets exist only in a temporary
directory and are deleted. Only source/request positions and tokenizer facts
are published. No model weights, CTranslate2 or Transformers are installed.
"""
from __future__ import annotations

import argparse
import base64
from copy import deepcopy
import hashlib
import importlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

REFERENCE = dict(
    repository='Oleksii-debug/AudioTacticalFPS',
    commit='ecbc12873332cf7e85e74fb38abcb243533bb2f5',
    original_commit='b3bfffc2c986236ce2e5ed9a577e509666df6ea0',
    product_tree='89ee219ea711cf413b1962a7e5f2f4af00c688bc',
    worker_blob='2e87a3da0a868d509965eb97900e1dab8b5e00fd',
    run_id=47029565614, artifact_id=15689762190, artifact_bytes=410982,
    artifact_sha256='0e94e66aa90ce301b164e9bc123ec2b7503a1b5d5bb2e8432fd921f70afc14f5',
)
MODEL_LABEL = 'opus-mt-tc-big-en-zle-zle-en-pinned-cpu-int8'
TOKEN_FILES = ('config.json', 'source.spm', 'tokenizer_config.json',
               'special_tokens_map.json', 'vocab.json')
PINS = {
    "en-uk": {
        "config.json": {
            "size": 1076,
            "sha256": "962d235879c9def4cfdf140be81436d4fb9da25271dd69079df2c90b459f1332"
        },
        "source.spm": {
            "size": 802747,
            "sha256": "3612abfe04bf08344ba91115f0e15e228a7a15a621ea856bfd548097dbaeb43c"
        },
        "tokenizer_config.json": {
            "size": 339,
            "sha256": "41deeedfc0e3ce366d6bde180dee025a8ca1bcd62b1451889301e8ea4bcbb609"
        },
        "special_tokens_map.json": {
            "size": 65,
            "sha256": "09059cedc26bc46bc09a52f05b92d4922e11917e87f3b92059bb1a63a59ab2c4"
        },
        "vocab.json": {
            "size": 2510527,
            "sha256": "41dbdff4a0b5a6ab125715c3342c5ce6516e93ffd49608813240403f036c5efb"
        }
    },
    "uk-en": {
        "config.json": {
            "size": 1076,
            "sha256": "c3a0d99762cd5009ab0d9e793fab27b02a8362bb366191a58af677ea712c1263"
        },
        "source.spm": {
            "size": 1016851,
            "sha256": "a982dbb9362861151e36b0db1595b324cd1ce09acf46ce1f4d6d624e11c5807f"
        },
        "tokenizer_config.json": {
            "size": 339,
            "sha256": "1c99d6f6250779f482836b8380d5fdcaa3ab8c7b6f332a6fcec1d8040eeb6c00"
        },
        "special_tokens_map.json": {
            "size": 65,
            "sha256": "09059cedc26bc46bc09a52f05b92d4922e11917e87f3b92059bb1a63a59ab2c4"
        },
        "vocab.json": {
            "size": 2492486,
            "sha256": "92148daf001ba378588442dfcdc7c4529210f2f28635ebc092faecf508190680"
        }
    }
}
CONVERTED_VOCABULARIES = {
    'en-uk': dict(size=2090587, sha256='f7eca39e48e45e92fb1ab9689ba7ba0c4310ae268c248db112c0dcba2f2ba32c'),
    'uk-en': dict(size=2076466, sha256='b5a35f2050eba451db60ea0f740e8ebabd473f3d1b1ff4e106cd9ec134828309'),
}
VOCABULARY_SOURCES = (
    'https://github.com/OpenNMT/CTranslate2/blob/88e735ac42a2a97c7c10daec4e7ce9db49edf562/python/ctranslate2/converters/transformers.py',
    'https://github.com/OpenNMT/CTranslate2/blob/88e735ac42a2a97c7c10daec4e7ce9db49edf562/python/ctranslate2/specs/model_spec.py',
    'https://github.com/huggingface/transformers/blob/47b0e478f324b54f177ea7998a0791870fdd0324/src/transformers/models/marian/tokenization_marian.py',
)
CASE_IDS = tuple(f'Q{index:03d}' for index in range(1, 33))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate JSON key.')
        result[key] = value
    return result


def stable(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def read(path, maximum=8 * 1024**2):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and 0 <= before.st_size <= maximum, 'Expected a bounded regular single-link file.')
    with path.open('rb') as stream:
        require(stable(os.fstat(stream.fileno())) == stable(before), 'Input changed before opening.')
        raw = stream.read(maximum + 1)
        require(stable(os.fstat(stream.fileno())) == stable(before), 'Open input changed while reading.')
    require(len(raw) == before.st_size and stable(path.lstat()) == stable(before),
            'Input changed while reading.')
    return raw


def identity(raw):
    return dict(size=len(raw), sha256=hashlib.sha256(raw).hexdigest())


def value(path):
    return json.loads(read(path).decode('utf-8'), object_pairs_hook=unique)


def git(product, *arguments):
    return subprocess.check_output(['git', '-C', str(product), *arguments])


def source_snapshot(product):
    require(git(product, 'rev-parse', 'HEAD').decode().strip() == REFERENCE['commit'],
            'The diagnostic requires the exact frozen application checkout.')
    require(git(product, 'rev-parse', 'HEAD:carr-library').decode().strip() ==
            REFERENCE['product_tree'], 'The original and repeated product subtree differ.')
    scopes = ('carr-library/src', 'carr-library/bootstrap', 'carr-library/pyproject.toml',
              'carr-library/scripts/res09_local_runtime_probe.py',
              'carr-library/scripts/res09_quality_cases.py',
              'carr-library/scripts/res09_opus_inputs.py')
    snapshot = {}
    for entry in git(product, 'ls-tree', '-r', '-z', 'HEAD', '--', *scopes).split(b'\0'):
        if not entry:
            continue
        metadata, name = entry.split(b'\t', 1)
        mode, kind, oid = metadata.decode('ascii').split()
        require(mode in ('100644', '100755') and kind == 'blob', 'Unexpected frozen source entry.')
        name = name.decode('utf-8')
        path = product / name
        require(path.resolve().is_relative_to(product), 'Frozen source escaped its checkout.')
        raw = read(path, 16 * 1024**2)
        actual = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
        require(actual == oid, 'Frozen application source bytes differ from Git.')
        snapshot[name] = dict(git_blob=oid, **identity(raw))
    require(snapshot and snapshot['carr-library/src/carr_library/assistant/translation_worker.py']['git_blob']
            == REFERENCE['worker_blob'], 'Wrong frozen worker.')
    return snapshot


def reference_inventory(metadata_path, evidence):
    metadata = value(metadata_path)
    workflow = metadata.get('workflow_run', {})
    require(metadata.get('id') == REFERENCE['artifact_id']
            and metadata.get('name') == 'res09-opus-evidence-' + REFERENCE['commit']
            and metadata.get('size_in_bytes') == REFERENCE['artifact_bytes']
            and metadata.get('digest') == 'sha256:' + REFERENCE['artifact_sha256']
            and metadata.get('expired') is False
            and workflow.get('id') == REFERENCE['run_id']
            and workflow.get('head_sha') == REFERENCE['commit'], 'Wrong reference artifact.')
    for name, expected in (('product-commit.txt', REFERENCE['commit']),
                           ('product-tree.txt', REFERENCE['product_tree']),
                           ('worker-blob.txt', REFERENCE['worker_blob'])):
        require(read(evidence / name, 1024).decode('ascii').strip() == expected,
                'Extracted reference source identity differs.')
    records, inventories = {}, {}
    for pair in PINS:
        inventories[pair] = {}
        for kind in ('source', 'converted'):
            before_path, after_path = (evidence / f'{pair}-{kind}-{phase}.json'
                                       for phase in ('before', 'after'))
            before, after = read(before_path), read(after_path)
            require(before == after, 'The reference inventory changed during the actual experiment.')
            records[before_path.name], records[after_path.name] = identity(before), identity(after)
            inventories[pair][kind] = json.loads(before, object_pairs_hook=unique)
        require(all(inventories[pair]['source'].get(name) == expected
                    for name, expected in PINS[pair].items()),
                'Reference source inventory differs from the actual acquisition-console pins.')
        require(inventories[pair]['converted'].get('shared_vocabulary.json') ==
                CONVERTED_VOCABULARIES[pair], 'Wrong actual converted vocabulary inventory.')
    return inventories, records


def tokenizer_inputs(acquisition, inventory, scratch):
    for pair in PINS:
        root = scratch / pair
        root.mkdir()
        pins = acquisition.PAIRS[pair]
        for name in TOKEN_FILES:
            expected = inventory[pair]['source'][name]
            require(expected == PINS[pair][name], 'Tokenizer input pin changed.')
            url = ('https://huggingface.co/' + pins['repository'] + '/resolve/' +
                   pins['revision'] + '/' + name)
            # Reuse only the frozen bounded downloader, never acquire()/convert().
            acquisition.download(url, root / name, expected['size'])
            require(identity(read(root / name)) == expected, 'Downloaded tokenizer input differs.')


def vocabulary(root, expected):
    official = value(root / 'vocab.json')
    require(type(official) is dict and official
            and all(type(token) is str and type(index) is int and index >= 0
                    for token, index in official.items()), 'Invalid official token inventory.')
    metadata = value(root / 'tokenizer_config.json')
    specials = value(root / 'special_tokens_map.json')
    config = value(root / 'config.json')
    merged, reconstruction = dict(official), True
    additions = metadata.get('added_tokens_decoder', {})
    if type(additions) is not dict:
        reconstruction = False
    else:
        for index, token in additions.items():
            if not (type(index) is str and re.fullmatch(r'0|[1-9][0-9]*', index)
                    and type(token) is dict and type(token.get('content')) is str):
                reconstruction = False
                break
            merged[token['content']] = int(index)
    def contents(item):
        if type(item) is str:
            return [item]
        if type(item) is dict and type(item.get('content')) is str:
            return [item['content']]
        if type(item) is list:
            return [token for entry in item for token in contents(entry)]
        if item is None:
            return []
        raise ValueError('Unhandled special-token metadata.')
    try:
        configured = [token for item in specials.values() for token in contents(item)]
        configured += [token for name, item in metadata.items()
                       if name.endswith('_token') or name == 'additional_special_tokens'
                       for token in contents(item)]
        reconstruction &= all(token in merged for token in configured)
    except (AttributeError, ValueError):
        reconstruction = False
    size = config.get('vocab_size')
    reconstruction &= (type(size) is int and size > 0 and
                       len(set(merged.values())) == len(merged))
    candidate, observed = None, None
    if reconstruction:
        # v4.9.1 ModelLoader, BartLoader, MarianMTLoader and _save_vocabulary.
        candidate = [token for token, _ in sorted(merged.items(), key=lambda item: item[1])]
        candidate = candidate[:size]
        if candidate and candidate[-1] == '<pad>':
            candidate.pop()
        observed = identity(json.dumps(candidate, indent=2).encode('utf-8'))
    exact = observed == expected
    selected = frozenset(candidate) if exact else frozenset(official)
    return selected, dict(
        scope='EXACT_RECORDED_CT2_SOURCE_VOCABULARY' if exact else 'ONLY_OFFICIAL_VOCAB_COVERAGE',
        official_tokens=len(official), selected_tokens=len(selected),
        derived_vocabulary=observed, recorded_vocabulary=expected,
        configured_additions_handled=reconstruction, exact_converted_identity=exact)


def positions(job, job_parts, fixtures):
    source, target = job['source_language'], job['target_language']
    parts, mask = job_parts(job)
    require(''.join(parts) == job['source_text'], 'Frozen job parts omit or reorder source.')
    sections, offset, fragments = [], 0, []
    for document_index, document in enumerate(job['structure']['documents']):
        if document_index:
            fragments.append('\n\n')
            offset += 2
        active = None
        document_start = offset
        for section_index, section in enumerate(document['sections']):
            text = section['text']
            marker = re.fullmatch(r'RES09-(Q[0-9]{3})', text.strip())
            if section['kind'] == 'literal' and marker:
                active = marker[1]
                require(active in CASE_IDS, 'Unexpected frozen case marker.')
            sections.append(dict(document=document_index, section=section_index,
                kind=section['kind'], case_id=active if document_index == 0 else None,
                role='long_document' if document_index else 'case' if active else 'initial_note',
                start=offset, end=offset + len(text), document_start=document_start))
            fragments.append(text)
            offset += len(text)
        if document_index == 1:
            long_text = ''.join(section['text'] for section in document['sections'])
            require(long_text == fixtures[source][1] and len(long_text) % 60 == 0,
                    'The complete frozen long document changed.')
            unit = long_text[:len(long_text) // 60]
            require(unit * 60 == long_text, 'The 60 long-document units changed.')
    require(''.join(fragments) == job['source_text'], 'Document positions differ from accepted source.')
    expected, offset = [], 0
    for part_index, (part, remote) in enumerate(zip(parts, mask, strict=True)):
        end = offset + len(part)
        if remote:
            matches = [section for section in sections if section['start'] <= offset and end <= section['end']]
            require(len(matches) == 1, 'A request does not belong to exactly one retained section.')
            section = matches[0]
            row = dict(source=source, target=target, part_index=part_index,
                source_start=offset, source_end=end, source_characters=len(part),
                source_sha256=hashlib.sha256(part.encode()).hexdigest(),
                document=section['document'], section=section['section'],
                section_kind=section['kind'], case_id=section['case_id'], role=section['role'],
                text=part)
            if row['role'] == 'long_document':
                length = len(fixtures[source][1]) // 60
                row['long_units'] = [1 + (offset - section['document_start']) // length,
                                     1 + (end - 1 - section['document_start']) // length]
            expected.append(row)
        offset = end
    require({row['case_id'] for row in expected if row['role'] == 'case'} == set(CASE_IDS)
            and any(row['role'] == 'initial_note' for row in expected)
            and any(row['role'] == 'long_document' for row in expected),
            'The complete cases, note or long document are missing from requests.')
    return expected


def capture(probe, worker):
    from carr_library import providers
    from carr_library.assistant import translation
    from carr_library.assistant.translation_state import job_parts
    observed, submitted = [], []
    actual_transport, actual_submit = providers.DirectTransport, translation.TranslationService.submit
    class IdentityTransport:
        def get(self, profile, route, headers, **options):
            require(route == '/languages' and not headers, 'Unexpected synthetic discovery request.')
            return json.dumps(worker.CATALOG).encode()
        def post(self, profile, route, payload, headers, **options):
            require(route == '/translate' and not headers, 'Unexpected synthetic translation request.')
            q, source, target = worker.request(payload)
            observed.append((q, source, target, hashlib.sha256(payload).hexdigest()))
            require(len(observed) <= 256, 'Frozen request sequence exceeded its allowance.')
            return json.dumps(dict(translatedText=q), ensure_ascii=False).encode()
    def submit_observer(service, *args, **kwargs):
        result = actual_submit(service, *args, **kwargs)
        # Read-only observation after the real durable submit; no altered job.
        submitted.append(deepcopy(service.jobs.load(result)))
        return result
    providers.DirectTransport = IdentityTransport
    translation.TranslationService.submit = submit_observer
    try:
        with TemporaryDirectory(prefix='res09-SYNTHETIC-IDENTITY-CAPTURE-') as temporary:
            directory = Path(temporary) / 'DO_NOT_PUBLISH_SYNTHETIC_PROBE'
            internal = probe.run('http://127.0.0.1:5000', MODEL_LABEL, directory, quality_review=True)
            require(internal['linguistic_quality'] == 'NOT_RUN' and len(submitted) == 2,
                    'Synthetic request capture changed its frozen contract.')
            expected = [row for job in submitted for row in positions(job, job_parts, probe.FIXTURES)]
            require([(row['text'], row['source'], row['target']) for row in expected] ==
                    [item[:3] for item in observed], 'Captured requests differ from original persisted parts.')
            require([job['source_language'] for job in submitted] == ['en', 'uk'],
                    'Frozen direction order changed.')
            # The unchanged probe's temporary APPLICATION_PATH_PASS/quality
            # files are deliberately neither returned, copied nor uploaded.
    finally:
        providers.DirectTransport = actual_transport
        translation.TranslationService.submit = actual_submit
    for index, (row, request) in enumerate(zip(expected, observed, strict=True), 1):
        row['request_position'] = index
        row['wire_sha256'] = request[3]
    corpus = []
    for source in ('en', 'uk'):
        selected = [row for row in expected if row['source'] == source]
        for index, row in enumerate(selected, 1):
            row['direction_request_position'] = index
        corpus.append(dict(direction=source + '-' + ('uk' if source == 'en' else 'en'),
            requests=len(selected), case_requests=sum(row['role'] == 'case' for row in selected),
            note_requests=sum(row['role'] == 'initial_note' for row in selected),
            long_requests=sum(row['role'] == 'long_document' for row in selected),
            original_note=identity(probe.FIXTURES[source][0].encode()),
            original_long_document=identity(probe.FIXTURES[source][1].encode()),
            long_document_units=60,
            cases=[dict(id=case, request_positions=[row['request_position'] for row in selected
                                                   if row['case_id'] == case]) for case in CASE_IDS]))
    return expected, corpus


def token_details(tokens):
    counts = {}
    for position, token in tokens:
        item = counts.setdefault(token, dict(
            sha256=hashlib.sha256(token.encode()).hexdigest(),
            codepoints=[f'U+{ord(character):04X}' for character in token], positions=[]))
        item['positions'].append(position)
    return list(counts.values())


def coverage(worker, processor, selected_vocabulary, row):
    checks, stage = [], 'whole_source_encoding'
    direction = SimpleNamespace(source_sp=processor, source_vocabulary=selected_vocabulary,
                                marker='>>ukr<<' if row['target'] == 'uk' else None)
    def encode(text):
        pieces = processor.encode(text, out_type=str)
        missing = [(index, token) for index, token in enumerate(pieces) if token not in selected_vocabulary]
        special = [(index, token) for index, token in enumerate(pieces)
                   if token in (worker.EOS, '<pad>', '<s>', '<unk>')
                   or re.fullmatch(r'>>[^<>]+<<', token)]
        checks.append(dict(stage=stage, source_characters=len(text),
            source_sha256=hashlib.sha256(text.encode()).hexdigest(),
            sentencepiece_tokens=len(pieces), missing_count=len(missing), reserved_count=len(special),
            missing_tokens=token_details(missing), reserved_tokens=token_details(special)))
        return worker.MarianDirection.encode(direction, text)
    result = dict(encoding_checks=checks)
    try:
        whole = encode(row['text'])
        require(1 < len(whole) <= worker.MAX_INPUT_TOKENS, 'Frozen whole-token allowance exceeded.')
        stage = 'span_partition'
        spans = worker.source_spans(encode, row['text'])
        stage = 'span_revalidation'
        count = worker.validate_spans(encode, row['text'], spans)
        result.update(source_preparation_accepted=True, input_tokens=len(whole), native_spans=count,
            spans=[dict(start=start, end=end, tokens=None if tokens is None else len(tokens))
                   for start, end, tokens in spans])
    except (ValueError, RuntimeError, UnicodeError) as error:
        result.update(source_preparation_accepted=False, rejection_stage=stage,
                      error_class=type(error).__name__)
    # No infer(), Translator, translate_batch(), output decoding or verdict.
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--metadata', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    product, evidence = args.product.resolve(), args.evidence.resolve()
    require(not args.output.exists(), 'Choose a new tokenizer diagnostic output directory.')
    snapshot = source_snapshot(product)
    inventories, evidence_records = reference_inventory(args.metadata, evidence)
    library = product / 'carr-library'
    sys.path[:0] = [str(library / 'src'), str(library), str(library / 'scripts')]
    acquisition = importlib.import_module('res09_opus_inputs')
    probe = importlib.import_module('res09_local_runtime_probe')
    worker = importlib.import_module('carr_library.assistant.translation_worker')
    import sentencepiece
    require(importlib.metadata.version('sentencepiece') == '0.2.3', 'Wrong tokenizer version.')
    require(all(importlib.util.find_spec(name) is None for name in ('torch', 'ctranslate2', 'transformers')),
            'The tokenizer-only environment must not install a neural translation stack.')
    with TemporaryDirectory(prefix='res09-tokenizer-inputs-') as temporary:
        scratch = Path(temporary)
        tokenizer_inputs(acquisition, inventories, scratch)
        processors, vocabularies, vocab_evidence = {}, {}, {}
        for pair in PINS:
            processors[pair] = sentencepiece.SentencePieceProcessor(model_file=str(scratch / pair / 'source.spm'))
            vocabularies[pair], vocab_evidence[pair] = vocabulary(
                scratch / pair, inventories[pair]['converted']['shared_vocabulary.json'])
        def offline_audit(event, arguments):
            if event in ('socket.connect', 'socket.bind', 'socket.getaddrinfo', 'socket.gethostbyname',
                         'socket.sendto', 'socket.sendmsg', 'subprocess.Popen', 'os.system', 'os.posix_spawn'):
                raise PermissionError('Tokenizer diagnostic performs no network or child execution after acquisition.')
        sys.addaudithook(offline_audit)
        requests, corpus = capture(probe, worker)
        for row in requests:
            pair = row['source'] + '-' + row['target']
            row['vocabulary_scope'] = vocab_evidence[pair]['scope']
            row.update(coverage(worker, processors[pair], vocabularies[pair], row))
            del row['text']
        for pair in PINS:
            for name in TOKEN_FILES:
                require(identity(read(scratch / pair / name)) == PINS[pair][name],
                        'Tokenizer inputs changed during diagnosis.')
    for name, expected in snapshot.items():
        require(identity(read(product / name, 16 * 1024**2)) ==
                {key: expected[key] for key in ('size', 'sha256')}, 'Frozen source changed during capture.')
    require(not any(name == prefix or name.startswith(prefix + '.')
                    for name in sys.modules for prefix in ('torch', 'ctranslate2', 'transformers')),
            'Unexpected neural translation import.')
    report = dict(schema='res09-tokenizer-coverage/1',
        mode='SYNTHETIC_IDENTITY_CAPTURE', translation_inference='NO_INFERENCE',
        quality_review='NOT_PERFORMED', reference=REFERENCE,
        source_snapshot=snapshot, original_inventory_files=evidence_records, tokenizer_inputs=PINS,
        sentencepiece_version='0.2.3', python=sys.version,
        vocabulary_derivation_sources=VOCABULARY_SOURCES, vocabularies=vocab_evidence,
        corpus=corpus, requests=requests,
        scope='Complete intended frozen request sequence; synthetic responses only. No causal or linguistic verdict.')
    raw = (json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + '\n').encode()
    require(len(raw) <= 2 * 1024**2, 'Tokenizer diagnostic exceeds its bounded report allowance.')
    args.output.mkdir(mode=0o700)
    (args.output / 'tokenizer-coverage.json').write_bytes(raw)
    print('RES09_TOKENIZER_COVERAGE ' + json.dumps(dict(
        file='tokenizer-coverage.json', **identity(raw), base64=base64.b64encode(raw).decode('ascii')),
        sort_keys=True, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
