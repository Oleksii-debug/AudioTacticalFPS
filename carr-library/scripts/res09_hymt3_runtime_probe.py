"""Native Hy-MT3 public-text probe; execution is not linguistic acceptance."""
from __future__ import annotations

import argparse
from hashlib import sha256
import http.client
import io
import json
from pathlib import Path
import re
import socket
from time import monotonic
import urllib.parse

import res09_quality_cases as quality
import res09_hymt3_protocol as wire
import res09_hymt3_assets as assets

MAX_CASES = 96
REQUEST_SECONDS = 180


def write_raw(path, raw):
    stream, primary = None, None
    try:
        stream = Path(path).open('xb')
        if stream.write(raw) != len(raw):
            raise OSError('Incomplete raw evidence write.')
        stream.flush()
    except BaseException as exc:
        primary = exc
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as exc:
                primary = assets.retain(primary, exc, 'Raw evidence cleanup')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def save(path, value):
    write_raw(path, wire.encode(value) + b'\n')


def read_json(path, maximum=wire.MAX_RESPONSE):
    with Path(path).open('rb') as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError('A public fixture/evidence input exceeds its bound.')
    return wire.decode(raw), raw


def inventory(scripts):
    rows = []
    if len(quality.CASES) != 32 or [row[0] for row in quality.CASES] != [
            'Q' + str(number).zfill(3) for number in range(1, 33)]:
        raise ValueError('The unchanged 32-pair corpus inventory changed.')
    groups = [('frozen64', quality.CASES)]
    for name, filename, prefix, schema in (
        ('previous16', 'res09_hplt_holdout.json', 'H', 'res09-hplt-independent-holdout/1'),
        ('fresh16', 'res09_translategemma_holdout.json', 'T', 'res09-translategemma-fresh-holdout/1')):
        value, _ = read_json(scripts / filename)
        if (value.get('schema') != schema or type(value.get('cases')) is not list
                or len(value['cases']) != 8
                or [row.get('id') for row in value['cases']] !=
                   [prefix + str(number).zfill(3) for number in range(1, 9)]):
            raise ValueError('A fixed eight-pair inventory changed.')
        group = []
        for row in value['cases']:
            if set(row) != {'id', 'en', 'uk', 'checklist'}:
                raise ValueError('A fixed holdout row changed shape.')
            group.append((row['id'], row['en'], row['uk'], row['checklist']))
        groups.append((name, group))
    for name, group in groups:
        for source, target in (('en', 'uk'), ('uk', 'en')):
            for case_id, en, uk, checklist in group:
                text, reference = (en, uk) if source == 'en' else (uk, en)
                wire.plain(text)
                wire.plain(reference)
                rows.append({'id': case_id, 'scope': name, 'direction': source + '-' + target,
                             'source_language': source, 'target_language': target,
                             'source': text, 'reference': reference, 'checklist': checklist})
    if len(rows) != MAX_CASES or len({(r['direction'], r['id']) for r in rows}) != MAX_CASES:
        raise ValueError('The original 96-case inventory is incomplete or duplicated.')
    return rows


def remaining(deadline):
    seconds = deadline - monotonic()
    if seconds <= 0:
        raise TimeoutError('The native request exceeded its fixed deadline.')
    return seconds


class DeadlineInput(io.RawIOBase):
    """Each actual recv, including header reads, consumes the same deadline.

    HTTPResponse in the pinned CPython 3.11.18 uses makefile("rb") only.
    This reader borrows the socket; Exchange retains and closes that socket
    after the response/file wrappers. No descriptor is duplicated or handed off.
    """
    def __init__(self, connection, deadline):
        super().__init__()
        self.connection, self.deadline = connection, deadline

    def readable(self):
        return True

    def readinto(self, buffer):
        self.connection.settimeout(remaining(self.deadline))
        return self.connection.recv_into(buffer)


class ResponseSocket:
    def __init__(self, reader):
        self.reader = reader

    def makefile(self, mode):
        if mode != 'rb':
            raise ValueError('The fixed native response needs a binary reader.')
        return self.reader


class Exchange:
    """One numeric socket; no credentials, proxies, redirects or deadline reset."""
    def __init__(self, origin, folder):
        if not re.fullmatch(r'http://127\.0\.0\.1:[1-9][0-9]{0,4}', origin):
            raise ValueError('Only a literal numeric local endpoint is allowed.')
        port = urllib.parse.urlsplit(origin).port
        if not 1 <= port <= 65535:
            raise ValueError('Invalid local port.')
        self.origin, self.folder, self.port = origin, Path(folder), port

    def call(self, label, route, body):
        if route not in ('/tokenize', '/completion') or not re.fullmatch(r'[a-z][a-z0-9_-]{0,40}', label):
            raise ValueError('Unsupported exact native probe operation.')
        raw = wire.encode(body)
        if len(raw) > 64 * 1024:
            raise ValueError('The native request exceeds its bound.')
        write_raw(self.folder / (label + '.request.json'), raw)
        started, response, primary = monotonic(), None, None
        deadline = started + REQUEST_SECONDS
        connection, reader, chunks, received = None, None, [], b''
        record = {'route': route, 'request_sha256': wire.digest(raw),
                  'request_bytes': len(raw), 'status': 'FAIL', 'response_complete': False}
        try:
            # Both routes and the numeric host/port are admitted above. A single
            # bounded request is sent directly; no proxy or redirect machinery.
            header = ('POST ' + route + ' HTTP/1.1\r\n'
                'Host: 127.0.0.1:' + str(self.port) + '\r\n'
                'Content-Type: application/json\r\nAccept-Encoding: identity\r\n'
                'User-Agent: Resonance-prospective-Hy-MT3/1\r\nConnection: close\r\n'
                'Content-Length: ' + str(len(raw)) + '\r\n\r\n').encode('ascii')
            connection = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            connection.settimeout(remaining(deadline))
            connection.connect(('127.0.0.1', self.port))
            connection.settimeout(remaining(deadline))
            connection.sendall(header + raw)
            remaining(deadline)
            reader = io.BufferedReader(DeadlineInput(connection, deadline))
            response = http.client.HTTPResponse(ResponseSocket(reader), method='POST')
            response.begin()
            remaining(deadline)
            record['http_status'] = response.status
            if 300 <= response.status < 400:
                raise ValueError('The owned native endpoint redirected a public request.')
            count = 0
            while True:
                remaining(deadline)
                block = response.read1(min(64 * 1024, wire.MAX_RESPONSE - count + 1))
                if block:
                    # Retain actual bytes before refusing a late completion.
                    count += len(block)
                    chunks.append(block)
                remaining(deadline)
                if not block:
                    if response.length not in (None, 0):
                        raise ValueError('The native response ended before its declared length.')
                    record['response_complete'] = True
                    break
                if count > wire.MAX_RESPONSE:
                    raise ValueError('The native HTTP response exceeded its byte allowance.')
            if response.status != 200:
                raise ValueError('The owned endpoint did not return a complete successful response.')
            remaining(deadline)
            record['status'] = 'HTTP_PASS'
        except BaseException as exc:
            primary = exc
        finally:
            for resource, label_text in ((response, 'Native HTTP response cleanup'),
                    (reader, 'Native HTTP reader cleanup'), (connection, 'Native HTTP socket cleanup')):
                if resource is not None:
                    try:
                        resource.close()
                    except BaseException as exc:
                        primary = assets.retain(primary, exc, label_text)
            try:
                received = b''.join(chunks)
                record.update(response_bytes=len(received), response_sha256=wire.digest(received))
            except BaseException as exc:
                primary = assets.retain(primary, exc, 'Original HTTP byte accounting')
            try:
                write_raw(self.folder / (label + '.response.json'), received)
            except BaseException as exc:
                primary = assets.retain(primary, exc, 'Original HTTP response retention')
            try:
                record['seconds'] = monotonic() - started
                if primary is not None:
                    record.update(status='FAIL', error=assets.error_text(primary))
                save(self.folder / (label + '.exchange.json'), record)
            except BaseException as exc:
                primary = assets.retain(primary, exc, 'Original HTTP exchange receipt')
        if primary is not None:
            raise primary.with_traceback(primary.__traceback__)
        return received, record


def one_case(row, folder, metadata, exchange_factory, *, recipe=wire.BASELINE_RECIPE):
    selected_sampling = wire.sampling_for(recipe)
    folder.mkdir(mode=0o700)
    exchange = exchange_factory(folder)
    source = row['source']
    # Original fixtures survive a first request/transport failure; references
    # remain evidence only and are never included in either native request.
    write_raw(folder / 'source.txt', source.encode('utf-8'))
    save(folder / 'original-case.json', row)
    token_body = wire.tokenize_request(source, row['source_language'], row['target_language'])
    token_raw, token_record = exchange.call('token_without', '/tokenize', token_body)
    ids = wire.admit_tokens(token_raw, metadata)
    body = wire.request(ids, metadata, recipe=recipe)
    raw, completion_record = exchange.call('completion', '/completion', body)
    result = dict(row, source_sha256=wire.digest(source.encode('utf-8')),
                  protocol=wire.PROTOCOL, family=wire.FAMILY,
                  recipe_id=recipe, requested_sampling=selected_sampling, observed_sampling=None,
                  response_admitted=False, linguistic_quality='NOT_REVIEWED',
                  quality_acceptance='NOT_ACCEPTED', prompt_tokens=len(ids),
                  tokenization={'without_special': token_record},
                  completion=completion_record, derivative=None, derivative_sha256=None)
    # A model's finite response refusal is retained and does not silently remove
    # the case from the 96-case diagnostic. Transport/ownership faults still stop.
    try:
        output = wire.response(raw, body, metadata, source,
                               row['source_language'], row['target_language'], recipe=recipe)
    except ValueError as exc:
        result['refusal'] = str(exc)
        try:
            observed = wire.decode(raw)
            output = observed.get('content') if type(observed) is dict else None
            if type(output) is not str:
                output = None
        except ValueError:
            output = None
    else:
        result['response_admitted'] = True
        # Only the already admitted fixed numeric fields enter ordinary stdout.
        # Full native generation_settings remain in the original response file.
        settings = wire.decode(raw)['generation_settings']
        result['observed_sampling'] = {key: settings[key] for key in selected_sampling}
    if output is not None:
        result.update(derivative=output, derivative_sha256=wire.digest(output.encode('utf-8')),
            unchanged_source=output == source,
            exact_identifiers=wire.identifiers(source) == wire.identifiers(output))
        write_raw(folder / 'output.txt', output.encode('utf-8'))
    save(folder / 'result.json', result)
    print('HYMT3_ORIGINAL_PAIR ' + json.dumps(result, ensure_ascii=True, allow_nan=False), flush=True)
    return result


def run(args):
    import qualify_res09_hymt3_source as owner
    recipe_id = getattr(args, 'recipe', wire.BASELINE_RECIPE)
    wire.sampling_for(recipe_id)
    root, identity = owner.admitted_source(args.product, args.source_commit)
    if args.origin != wire.ORIGIN or not args.allow_loopback:
        raise PermissionError('The explicit fixed prospective local endpoint is required.')
    lock, _ = assets.load_lock(root)
    selected_recipe, _ = assets.load_recipe(root, recipe_id)
    metadata, metadata_raw = read_json(args.metadata)
    if wire.digest(metadata_raw) != args.metadata_sha256:
        raise ValueError('The authenticated GGUF metadata receipt changed at handoff.')
    owner.gguf.admit(metadata)
    if lock['sampling'] != wire.SAMPLING or lock['prompt']['protocol'] != wire.PROTOCOL:
        raise ValueError('The fixed protocol differs from its immutable source lock.')
    rows = inventory(root / 'carr-library/scripts')
    folder = Path(args.output)
    if folder.exists() or folder.is_symlink():
        raise ValueError('Use a fresh owned evidence directory.')
    folder.mkdir(mode=0o700)
    report = {'schema': 'res09-hymt3-native-probe/1', 'status': 'FAIL',
              'source': identity, 'source_commit': args.source_commit,
              'family': wire.FAMILY, 'protocol': wire.PROTOCOL,
              'quality_acceptance': 'NOT_ACCEPTED', 'linguistic_quality': 'NOT_REVIEWED',
              'scope': 'Complete historical 96 directional cases, unchanged; no fresh holdout or installed provider claim.',
              'metadata_sha256': args.metadata_sha256, 'evaluation_recipe': selected_recipe, 'cases': []}
    primary = None
    try:
        for row in rows:
            report['cases'].append(one_case(row, folder / (row['direction'] + '-' + row['id']),
                metadata, lambda destination: Exchange(wire.ORIGIN, destination), recipe=recipe_id))
        if len(report['cases']) != MAX_CASES or not all(r['response_admitted'] for r in report['cases']):
            raise ValueError('Every original case is retained, but at least one native response was refused.')
        report['status'] = 'NATIVE_PROTOCOL_PASS'
    except BaseException as exc:
        primary = exc
        report['error'] = assets.error_text(exc)
    finally:
        try:
            _, after = owner.admitted_source(root, args.source_commit)
            if after != identity:
                raise ValueError('The actual source changed during the native probe.')
            report['source_after'] = after
        except BaseException as exc:
            primary = assets.retain(primary, exc, 'Final native-probe source admission')
        if primary is not None:
            report['status'] = 'FAIL'
        try:
            save(folder / 'runtime-evidence.json', report)
        except BaseException as exc:
            primary = assets.retain(primary, exc, 'Complete public probe receipt')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--origin', required=True)
    parser.add_argument('--metadata', type=Path, required=True)
    parser.add_argument('--metadata-sha256', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--allow-loopback', action='store_true', required=True)
    parser.add_argument('--recipe', choices=wire.RECIPE_IDS, default=wire.BASELINE_RECIPE)
    result = run(parser.parse_args(argv))
    print(json.dumps({'status': result['status'], 'cases': len(result['cases']),
                      'linguistic_quality': 'NOT_REVIEWED', 'quality_acceptance': 'NOT_ACCEPTED'}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
