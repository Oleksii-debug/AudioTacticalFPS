"""Read one pinned public publisher metadata snapshot; no model weights or inference."""
from __future__ import annotations

import argparse
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import signal
import time
import urllib.parse
import urllib.request

REPOSITORY = 'cross-encoder/mmarco-mMiniLMv2-L12-H384-v1'
REVISION = '1427fd652930e4ba29e8149678df786c240d8825'
FILES = {'README.md': 64 * 1024, 'config.json': 64 * 1024,
         'tokenizer_config.json': 64 * 1024, 'special_tokens_map.json': 64 * 1024,
         'tokenizer.json': 20 * 1024 * 1024}
TOKENIZER_SHA256 = '62c24cdc13d4c9952d63718d6c9fa4c287974249e16b7ade6d5a85e7bbb75626'


class PublisherRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlsplit(newurl)
        host = parsed.hostname or ''
        if (parsed.scheme != 'https' or parsed.username or parsed.password
                or parsed.port not in (None, 443)
                or not (host == 'huggingface.co' or host.endswith('.huggingface.co')
                        or host == 'hf.co' or host.endswith('.hf.co'))):
            raise ValueError('Publisher metadata redirected outside the declared HTTPS hosts.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    report = {'schema': 'res11-p5-publisher-metadata/1', 'repository': REPOSITORY,
              'revision': REVISION, 'status': 'INCOMPLETE', 'files': [], 'errors': [],
              'model_weights_downloaded': False, 'model_runtime_imported': False,
              'model_calls': 0, 'maximum_whole_seconds': 240, 'maximum_file_seconds': 180,
              'classification': 'METADATA_ONLY_NOT_MODEL_QUALIFICATION'}

    def checkpoint():
        temporary = args.output / 'metadata-receipt.pending'
        # This private staging path may remain after an alarm interrupted a checkpoint.
        with temporary.open('w', encoding='utf-8') as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write('\n')
        os.replace(temporary, args.output / 'metadata-receipt.json')

    def expired(signum, frame):
        raise TimeoutError('The bounded metadata acquisition deadline expired.')

    checkpoint()  # Retained even if the process is terminated before first I/O.
    previous_handler = signal.signal(signal.SIGALRM, expired)
    whole_deadline = time.monotonic() + 240
    opener = urllib.request.build_opener(PublisherRedirects)
    name, row = None, None
    try:
        for name, maximum in FILES.items():
            url = 'https://huggingface.co/' + REPOSITORY + '/resolve/' + REVISION + '/' + name
            request = urllib.request.Request(url, headers={'User-Agent': 'Resonance-pinned-metadata/1'})
            remaining = whole_deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('The whole metadata acquisition deadline expired.')
            partial = args.output / (name + '.partial')
            row = {'path': name, 'source_url': url, 'status': 'FETCHING',
                   'retained_path': partial.name, 'declared_max_bytes': maximum,
                   'maximum_retained_failure_prefix_bytes': maximum + 1,
                   'predeclared_sha256': TOKENIZER_SHA256 if name == 'tokenizer.json' else None}
            report['files'].append(row)
            checkpoint()
            # A hard Linux deadline also bounds open(), redirects and blocking reads.
            signal.setitimer(signal.ITIMER_REAL, min(180, remaining))
            size = 0
            with partial.open('xb') as stream:
                with opener.open(request, timeout=30) as response:
                    if response.status != 200:
                        raise ValueError('Publisher metadata request was not successful.')
                    while True:
                        chunk = response.read(min(64 * 1024, maximum - size + 1))
                        if not chunk:
                            break
                        stream.write(chunk)
                        size += len(chunk)
                        if size > maximum:
                            raise ValueError('Publisher metadata exceeded the declared file bound.')
            raw = partial.read_bytes()
            os.replace(partial, args.output / name)
            row.update(retained_path=name, bytes=len(raw), status='RECEIVED_UNVALIDATED',
                sha256=sha256(raw).hexdigest(),
                git_blob=sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest())
            checkpoint()  # Preserve the complete first body before content validation.
            if not raw:
                raise ValueError('Empty publisher metadata.')
            digest = sha256(raw).hexdigest()
            if name == 'tokenizer.json' and digest != TOKENIZER_SHA256:
                raise ValueError('The publisher tokenizer does not match the predeclared SHA256.')
            if name.endswith('.json'):
                json.loads(raw)
            else:
                text = raw.decode('utf-8')
                if 'license: apache-2.0' not in text:
                    raise ValueError('The pinned model card does not declare the reviewed Apache-2.0 license.')
            row['status'] = 'VERIFIED_AS_METADATA'
            checkpoint()
            signal.setitimer(signal.ITIMER_REAL, 0)
        report['status'] = 'COMPLETE_PINNED_METADATA'
    except Exception as exc:
        # Do not log redirected signed URLs or request headers.
        signal.setitimer(signal.ITIMER_REAL, 0)
        report['status'] = 'FAIL'
        if row is not None:
            row['status'] = 'FAIL'
            retained = args.output / row['retained_path']
            if retained.is_file():
                raw = retained.read_bytes()
                row.update(bytes=len(raw), sha256=sha256(raw).hexdigest(),
                    git_blob=sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest())
        report['errors'].append({'file': name, 'type': type(exc).__name__,
                                 'http_status': getattr(exc, 'code', None)})
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)
        checkpoint()
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(report['status'] != 'COMPLETE_PINNED_METADATA')


if __name__ == '__main__':
    raise SystemExit(main())
