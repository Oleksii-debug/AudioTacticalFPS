"""Exact P5 publisher resource registry; no network or inference imports.

Metadata bytes are the independently retained first publisher-only acquisition
48427243047/attempt1 (no model weights or inference). The graph identity is the
publisher's original LFS SHA256 at the same immutable revision.
"""
from hashlib import sha256
import json
import re

REPO = 'cross-encoder/mmarco-mMiniLMv2-L12-H384-v1'
REVISION = '1427fd652930e4ba29e8149678df786c240d8825'
GRAPH_LOCAL = 'model_quint8_avx2.onnx'

_FILES = (
    ('onnx/model_quint8_avx2.onnx', GRAPH_LOCAL, 118620016, 118620016,
     '6c2513767fb63d008a4377bef7a7a3555433d9436342bb53e35a3a72ffc52d4b'),
    ('tokenizer.json', 'tokenizer.json', 17082660, 17082660,
     '62c24cdc13d4c9952d63718d6c9fa4c287974249e16b7ade6d5a85e7bbb75626'),
    ('README.md', 'README.md', 2278, 2278, '474736a65d6393a060119a8dc304563af67af4d8d86ccfee4a05dd0df107fc11'),
    ('config.json', 'config.json', 891, 891, 'cc2cfe51aa3fd759d21d21acf5dfd6994aa67a3c9210636d22e143699d336c77'),
    ('tokenizer_config.json', 'tokenizer_config.json', 435, 435, 'e7fbfbfa6347b4e414c1cee50d142e2c2f9a895dad68b068ae83a8b564c3837e'),
    ('special_tokens_map.json', 'special_tokens_map.json', 239, 239, '378eb3bf733eb16e65792d7e3fda5b8a4631387ca04d2015199c4d4f22ae554d'),
)


def manifest():
    return {'schema': 'carr-p5-publisher-model-manifest/1', 'repo': REPO,
            'revision': REVISION, 'license': 'Apache-2.0',
            'license_evidence': 'README.md metadata at this exact publisher revision',
            'metadata_provenance': {
                'source_commit': '828eff918989aa5da39e1dd38f8639e7bf8732f0',
                'run_id': 48427243047, 'attempt': 1, 'artifact_id': 16344427400,
                'original_zip_sha256': 'a297af43cb309129271b507c9bdedbbe388ea70514d2f791e867b4ca9e9dc7e3',
                'original_receipt_sha256': '60ab6b6f6822f66b700b97b86237a2a161f56490e035685fc25cbfdee9f688e8',
                'weights_acquired': False, 'model_calls': 0,
            },
            'files': [dict(path=path, local=local, bytes=size, maximum_bytes=maximum, sha256=digest)
                      for path, local, size, maximum, digest in _FILES]}


def assert_sealed():
    for row in manifest()['files']:
        if not re.fullmatch('[0-9a-f]{64}', row['sha256']):
            raise ValueError('P5 publisher metadata is not sealed; no resource may be loaded.')


def manifest_identity():
    return sha256(json.dumps(manifest(), sort_keys=True, ensure_ascii=False,
                             separators=(',', ':'), allow_nan=False).encode()).hexdigest()
