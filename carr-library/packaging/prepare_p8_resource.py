"""Explicit, permanent-source preparation of the exact existing P8 resource.

Streams immutable publisher bytes through a sealed materialization recipe. No
protobuf reader, model engine, Actions artifact, account token or inference is
needed. A complete new external bundle is published only after both whole-file
identities match. This prepares files; it does not enable a retrieval profile.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import tempfile
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from carr_library import semantic_p8_registry as registry
from carr_library.audio.jobs import verified_reader
from carr_library.file_publication import publish_directory_no_replace
from carr_library.installation_lease import plain

HERE = Path(__file__).absolute().parent
SUPPORT = HERE if HERE.name == 'p8-resource' else HERE / 'p8-resource'
RECIPE = 'source-materialization.json'
RECIPE_SHA256 = 'd615189c3f239268391e6c7ee04caabb5c9f5ad38c8b24427ee4ed68cdd98a57'
LICENSE_SHA256 = 'cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30'
MANIFEST = 'p8-runtime.json'
CHUNK_BYTES = 1024 * 1024
RESERVE_BYTES = 256 * 1024 * 1024
MAX_SECONDS = 1800
HOSTS = frozenset(('huggingface.co', 'cdn-lfs.huggingface.co',
    'cdn-lfs-us-1.huggingface.co', 'cdn-lfs-eu-1.huggingface.co',
    'cas-bridge.xethub.hf.co', 'us.aws.cdn.hf.co', 'us.gcp.cdn.hf.co'))


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def check(cancelled, deadline):
    if cancelled():
        raise InterruptedError('P8 resource preparation cancelled.')
    if monotonic() >= deadline:
        raise TimeoutError('P8 resource preparation deadline exceeded.')


def decode(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'Duplicate resource metadata field.')
            result[key] = value
        return result
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
        parse_constant=lambda value: require(False, 'Nonfinite resource metadata.'))


def canonical(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')


def small_file(path, maximum=128 * 1024):
    info = plain(path)
    require(0 < info.st_size <= maximum, 'Resource metadata exceeds its bound.')
    with verified_reader(path) as source:
        raw = source.read(maximum + 1)
    require(len(raw) == info.st_size, 'Resource metadata changed while reading.')
    return raw


def validate_operations(value):
    source, output, operations = value['source'], value['output'], value['operations']
    require(type(operations) is list and 1 <= len(operations) <= 64,
            'Invalid materialization operation count.')
    cursor, produced, literal_bytes, result = 0, 0, 0, []
    for operation in operations:
        require(type(operation) is dict, 'Invalid materialization operation.')
        if set(operation) == {'copy'}:
            row = operation['copy']
            require(type(row) is dict and set(row) == {'offset', 'bytes'}
                    and type(row['offset']) is int and type(row['bytes']) is int
                    and row['offset'] >= cursor and row['bytes'] > 0
                    and row['offset'] + row['bytes'] <= source['bytes'],
                    'Materialization source ranges are not bounded and ordered.')
            cursor = row['offset'] + row['bytes']
            produced += row['bytes']
            result.append(('copy', row['offset'], row['bytes']))
        else:
            require(set(operation) == {'literal_base64'}
                    and type(operation['literal_base64']) is str
                    and len(operation['literal_base64']) <= 128 * 1024,
                    'Invalid materialization literal.')
            raw = base64.b64decode(operation['literal_base64'], validate=True)
            require(raw and base64.b64encode(raw).decode('ascii') == operation['literal_base64'],
                    'Noncanonical materialization literal.')
            literal_bytes += len(raw)
            require(literal_bytes <= 64 * 1024, 'Materialization literals exceed their bound.')
            produced += len(raw)
            result.append(('literal', raw))
        require(produced <= output['bytes'], 'Materialization exceeds its output bound.')
    require(produced == output['bytes'], 'Incomplete materialization recipe.')
    return result


def inputs():
    registry.assert_sealed()
    raw = small_file(SUPPORT / RECIPE)
    require(sha256(raw).hexdigest() == RECIPE_SHA256, 'The sealed materialization recipe changed.')
    recipe = decode(raw)
    manifest = registry.manifest()
    require(recipe['schema'] == 'resonance-p8-source-materialization/1'
            and recipe['source'] == {key: registry.DERIVATION['source_' + key]
                                     for key in ('bytes', 'sha256')}
            and recipe['output'] == {key: manifest['files'][0][key] for key in ('bytes', 'sha256')}
            and recipe['original_preparation_receipt_sha256']
                == registry.PREPARATION_PROVENANCE['original_receipt']['sha256'],
            'The recipe is not the original verified P8 derivation.')
    operations = validate_operations(recipe)
    license_raw = small_file(SUPPORT / 'LICENSE.txt')
    require(sha256(license_raw).hexdigest() == LICENSE_SHA256, 'The Apache license text changed.')
    metadata = [dict(row) for row in manifest['metadata_files'] if not row['local'].endswith('-api.json')]
    source = dict(recipe['source'], local='source-model_quantized.onnx',
        url='https://huggingface.co/' + registry.SOURCE_REPO + '/resolve/'
            + registry.SOURCE_REVISION + '/' + registry.DERIVATION['source_path'])
    tokenizer = dict(manifest['files'][1], url='https://huggingface.co/' + registry.OFFICIAL_REPO
        + '/resolve/' + registry.OFFICIAL_REVISION + '/tokenizer.json')
    return recipe, raw, license_raw, operations, source, tokenizer, metadata


def plan():
    recipe, raw, license_raw, _, source, tokenizer, metadata = inputs()
    return dict(action='PLAN_ONLY', model=registry.OFFICIAL_REPO,
        source_revision=registry.SOURCE_REVISION, model_identity=registry.manifest_identity(),
        download_bytes=source['bytes'] + tokenizer['bytes'] + sum(row['bytes'] for row in metadata),
        required_free_bytes=registry.BUNDLE_BYTES + RESERVE_BYTES + len(raw) + len(license_raw)
            + sum(row['bytes'] for row in metadata) + 128 * 1024,
        model_license='Apache-2.0', source='Immutable publisher revisions; no Actions artifact or account token.',
        notice='The existing P8 model resource is prepared without enabling a retrieval profile.',
        model_calls=0, production_activation=False, quality_acceptance='NOT_ASSESSED')


def checked_url(value):
    try:
        parsed = urlsplit(value)
        valid = (type(value) is str and len(value) <= 16384 and parsed.scheme == 'https'
                 and parsed.hostname in HOSTS and parsed.port in (None, 443)
                 and parsed.username is None and parsed.password is None and not parsed.fragment)
    except (TypeError, ValueError):
        valid = False
    require(valid, 'The resource request left the fixed HTTPS publisher hosts.')
    return parsed.hostname


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@contextmanager
def download(row, cancelled, deadline):
    current = row['url']
    opener = build_opener(ProxyHandler({}), NoRedirect())
    for hop in range(6):
        check(cancelled, deadline)
        checked_url(current)
        request = Request(current, headers={'Accept-Encoding': 'identity',
            'User-Agent': 'Resonance-explicit-P8-resource-setup/1'}, method='GET')
        try:
            response = opener.open(request, timeout=min(20, deadline - monotonic()))
        except HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308) and hop < 5:
                location = exc.headers.get('Location')
                exc.close()
                require(location, 'Publisher redirect has no destination.')
                current = urljoin(current, location)
                continue
            exc.close()
            raise ValueError('The fixed publisher resource request failed.') from None
        with response:
            checked_url(response.geturl())
            require(response.status == 200 and response.headers.get('Content-Encoding') in (None, 'identity'),
                    'A complete untransformed resource response is required.')
            length = response.headers.get('Content-Length')
            require(length is None or length.isascii() and length.isdecimal()
                    and int(length) == row['bytes'], 'Resource response length differs from its pin.')
            yield response
        return
    raise ValueError('Publisher redirect limit exceeded.')


def stream_materialize(source, output, source_row, output_row, operations, *, cancelled, deadline, parent):
    """Consume the entire source once, even the omitted spans, before acceptance."""
    source_hash, output_hash, cursor, produced = sha256(), sha256(), 0, 0

    def write(raw):
        nonlocal produced
        check(cancelled, deadline)
        require(shutil.disk_usage(parent).free >= RESERVE_BYTES, 'P8 resource free-space reserve exhausted.')
        require(produced + len(raw) <= output_row['bytes'], 'P8 output byte bound exceeded.')
        output.write(raw)
        output_hash.update(raw)
        produced += len(raw)

    def consume(count, keep):
        nonlocal cursor
        while count:
            check(cancelled, deadline)
            # HTTPResponse.read(size) can accumulate many socket receives while
            # a slow peer keeps resetting its inactivity timeout. read1 performs
            # one buffered read, so every returned portion reaches our overall
            # deadline and cancellation checks before another receive.
            block = source.read1(min(CHUNK_BYTES, count))
            require(bool(block) and len(block) <= min(CHUNK_BYTES, count), 'Publisher resource was truncated.')
            cursor += len(block)
            count -= len(block)
            source_hash.update(block)
            check(cancelled, deadline)
            if keep:
                write(block)

    for operation in operations:
        if operation[0] == 'literal':
            write(operation[1])
        else:
            consume(operation[1] - cursor, False)
            consume(operation[2], True)
    consume(source_row['bytes'] - cursor, False)
    check(cancelled, deadline)
    require(not source.read(1), 'Publisher resource exceeded its exact byte size.')
    require(cursor == source_row['bytes'] and source_hash.hexdigest() == source_row['sha256'],
            'Publisher resource SHA256 differs from its pin.')
    require(produced == output_row['bytes'] and output_hash.hexdigest() == output_row['sha256'],
            'Materialized resource differs from the original verified bytes.')
    check(cancelled, deadline)
    output.flush()
    os.fsync(output.fileno())
    return dict(source_bytes=cursor, source_sha256=source_hash.hexdigest(),
                bytes=produced, sha256=output_hash.hexdigest())


def prepare(destination, *, from_directory=None, allow_download=False,
            accept_license=False, cancelled=lambda: False):
    require(accept_license is True, 'Review and accept the Apache-2.0 model license before preparation.')
    require((from_directory is None) == (allow_download is True),
            'Select either explicit publisher download or one local source directory.')
    deadline = monotonic() + MAX_SECONDS
    check(cancelled, deadline)
    recipe, raw, license_raw, operations, source, tokenizer, metadata = inputs()
    target = Path(destination).absolute()
    require('..' not in target.parts, 'Choose a destination without parent traversal.')
    plain(target.parent, directory=True)
    require(not os.path.lexists(target), 'The P8 destination already exists.')
    installed = HERE.parent.parent if HERE.parent.name == 'tools' else HERE.parent
    require(not target.is_relative_to(installed) and not installed.is_relative_to(target),
            'Keep P8 resource files outside the application installation.')
    local = Path(from_directory).absolute() if from_directory is not None else None
    if local is not None:
        plain(local, directory=True)
        require(not target.is_relative_to(local) and not local.is_relative_to(target),
                'Keep the original source directory separate from the new bundle.')
    required = plan()['required_free_bytes']
    require(shutil.disk_usage(target.parent).free >= required, 'Insufficient space for the P8 resource and reserve.')
    records, files = [], {}

    @contextmanager
    def open_source(row):
        check(cancelled, deadline)
        if local is None:
            with download(row, cancelled, deadline) as response:
                yield response
        else:
            path = local / row['local']
            require(plain(path).st_size == row['bytes'], 'Local publisher resource size differs from its pin.')
            with verified_reader(path) as response:
                yield response

    scratch = tempfile.TemporaryDirectory(prefix='.p8-resource-', dir=target.parent)
    published, failure, result = False, None, None
    try:
        stage = Path(scratch.name) / 'bundle'
        stage.mkdir(mode=0o700)
        (stage / 'resource').mkdir(mode=0o700)
        (stage / 'metadata').mkdir(mode=0o700)
        for row, name, wanted, ops in [
                *[(row, 'metadata/' + row['local'], row, [('copy', 0, row['bytes'])]) for row in metadata],
                (tokenizer, 'resource/tokenizer.json', tokenizer, [('copy', 0, tokenizer['bytes'])]),
                (source, 'resource/model_no_yes.onnx', recipe['output'], operations)]:
            check(cancelled, deadline)
            with open_source(row) as incoming, (stage / name).open('xb') as outgoing:
                record = stream_materialize(incoming, outgoing, row, wanted, ops,
                    cancelled=cancelled, deadline=deadline, parent=stage)
            files[name] = {key: wanted[key] for key in ('bytes', 'sha256')}
            records.append(dict(path=name, **record))
        for name, body in ((RECIPE, raw), ('LICENSE.txt', license_raw)):
            check(cancelled, deadline)
            with (stage / name).open('xb') as output:
                output.write(body)
                output.flush()
                os.fsync(output.fileno())
            files[name] = dict(bytes=len(body), sha256=sha256(body).hexdigest())
        manifest = dict(schema='resonance-p8-local-resource/1',
            model_identity=registry.manifest_identity(), resource_directory='resource',
            official_repository=registry.OFFICIAL_REPO, official_revision=registry.OFFICIAL_REVISION,
            source_repository=registry.SOURCE_REPO, source_revision=registry.SOURCE_REVISION,
            recipe_sha256=RECIPE_SHA256, license='Apache-2.0', license_accepted=True,
            derivation=registry.DERIVATION, files=files,
            model_calls=0, production_activation=False, quality_acceptance='NOT_ASSESSED')
        with (stage / MANIFEST).open('xb') as output:
            output.write(canonical(manifest))
            output.flush()
            os.fsync(output.fileno())
        check(cancelled, deadline)
        plain(target.parent, directory=True)
        result = dict(status='PREPARED', destination=str(target), manifest=manifest,
                      acquisition=records, model_calls=0, production_activation=False)
        publish_directory_no_replace(stage, target)
        published = True
        # Publication is the commit point. A late cancellation must not misreport
        # an already published, fully verified directory as an aborted operation.
    except BaseException as error:
        failure = error
        raise
    finally:
        try:
            scratch.cleanup()
        except BaseException as cleanup_error:
            # Preserve the committed result and the original pre-commit error.
            # Exception messages may contain external addresses; record only the
            # bounded error class and our own private staging path.
            reason = type(cleanup_error).__name__[:64]
            if published:
                result['cleanup_warning'] = dict(
                    error=reason, staging_directory=scratch.name,
                    message='Resource published; empty private staging directory cleanup failed.')
            elif failure is not None:
                failure.add_note('Private P8 staging cleanup also failed (' + reason + ').')
            else:
                raise
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--download', action='store_true')
    mode.add_argument('--from-directory', type=Path)
    parser.add_argument('--accept-license', action='store_true')
    args = parser.parse_args(argv)
    if not args.download and args.from_directory is None:
        print(json.dumps(plan(), ensure_ascii=False, indent=2))
        return 0
    if args.output is None or not args.accept_license:
        parser.error('Preparation requires --output and --accept-license after reviewing the plan.')
    try:
        result = prepare(args.output, from_directory=args.from_directory,
            allow_download=args.download, accept_license=args.accept_license)
    except (Exception, KeyboardInterrupt) as exc:
        # Network exceptions can contain signed CDN addresses. Do not copy their
        # text into logs; the bounded local reason and error class are sufficient.
        reason = str(exc) if type(exc) in (ValueError, InterruptedError, TimeoutError) else 'resource_preparation_failed'
        print(json.dumps(dict(status='FAIL', error=type(exc).__name__, reason=reason, published=False)))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
