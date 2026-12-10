"""Exact P7 publisher registry sealed to original metadata and first graph inspection.

No network or inference imports. The derivative's original revision, one
unsigned graph and five unchanged metadata/tokenizer files are selected once. The
official base-model licence evidence is recorded separately from the derivative
card; its absence on the derivative card is never treated as a declaration.
"""
from hashlib import sha256
import json
import re

REPO = 'onnx-community/gte-multilingual-reranker-base'
REVISION = '5807a06097ed1e68331fec2201751ccaf356d96b'
BASE_REPO = 'Alibaba-NLP/gte-multilingual-reranker-base'
BASE_REVISION = "8215cf04918ba6f7b6a62bb44238ce2953d8831c"
BASE_CARD_SHA256 = "3d010454d2949f8188bb3496951594e19c35076652e04d203cbd7e20ef3a3871"
GRAPH_LOCAL = 'model_uint8.onnx'
BUNDLE_BYTES = 357945603
METADATA_PROVENANCE = {
    "source_commit": "4a4a973ab1adbfd0087f473c3c689ea3a21b22bb",
    "run_id": 48441669894,
    "attempt": 1,
    "artifact_id": 16352301599,
    "original_zip_sha256": "41e718b41ba39af157b67218a3142301340abe2fffa3fb641b29b4a1308152cd",
    "original_zip_digest_source": "GITHUB_ARTIFACT_API",
    "original_receipt_sha256": "b07c6734f2cb9f5862e53f0974743e9978eb9ff1df71333c22635dce427b849d",
    "receipt_bytes_source": "TIMESTAMP_STRIPPED_ORIGINAL_JOB_LOG_MATCHING_CAPTURE_SERIALIZATION",
    "weights_acquired": False,
    "model_calls": 0
}

GRAPH_INSPECTION_PROVENANCE = {
    "source_commit": "23f737d99801eece92fa6ad18afc1fa847a47580",
    "run_id": 48459310643,
    "attempt": 1,
    "job_id": 148855336045,
    "scope": "DIAGNOSTIC_ONLY",
    "execution_status": "COMPLETE",
    "receipt_path": "docs/release-control/evidence/plan6-first-p6-graph-inspection-20261209/graph-inspection.json",
    "receipt_blob": "855b55245f36aa41b78560ba94d573c6ea98558c",
    "receipt_bytes": 183873,
    "receipt_sha256": "18fc2d7caef82ffbeba3acebd85c911023ea7903739fdfd02aa4575a5f69039b",
    "original_job_log_sha256": "0db78f38b7426fd3036d2b29e9de463f83a4b999ae65a5ef4c7189e1539ceec5",
    "weights_acquired": True,
    "model_calls": 0,
    "operator_executions": 0,
    "external_tensor_files_read": 0,
    "source_unchanged": True,
    "original_graph": {
        "path": "onnx/model_quantized.onnx",
        "bytes": 340858200,
        "sha256": "ccf51dba7f8aa9205753761cfaa68c55f741792501463a3bf25d7e5bcdac7c35",
        "quantized_nodes": 50,
        "operand_type_counts": {
            "UINT8/INT8": 50
        }
    },
    "selected_graph": {
        "path": "onnx/model_uint8.onnx",
        "bytes": 340858200,
        "sha256": "42593339249e2d0c3e3e0a28fe12c0b099d78ebc594e6d710db00d941580063f",
        "quantized_nodes": 50,
        "operand_type_counts": {
            "UINT8/UINT8": 50
        },
        "unresolved_tensors": 0,
        "nested_graphs_not_inspected": 0,
        "local_functions_not_inspected": 0,
        "sparse_initializers_not_inspected": 0
    },
    "numeric_or_hardware_cause": "NOT_ESTABLISHED_BY_STRUCTURAL_INSPECTION"
}
PROSPECTIVE_SELECTION = {
    "path": "docs/acceptance/res11-p7-development-20261209/resource-selection.json",
    "blob": "6c3d432a70ab82588ea68d1512caafc5e226e707",
    "bytes": 5276,
    "sha256": "8a8dbc09a55a8b6ac846d8411d25c9c057103832bcf3f669808c00abb6847e90",
    "selection_before_candidate_inference": True,
    "native_calls_at_selection": 0,
    "quality_evaluations_at_selection": 0
}
_SEALED_MANIFEST_SHA256 = "581f73fd53fb26ab018da5a70b6317917eef7c490776636ce3222e864bc4ed6b"

_FILES = (
    ("onnx/model_uint8.onnx", GRAPH_LOCAL, 340858200, 340858200,
     "42593339249e2d0c3e3e0a28fe12c0b099d78ebc594e6d710db00d941580063f"),
    ("tokenizer.json", "tokenizer.json", 17082999, 17082999,
     "3ffb37461c391f096759f4a9bbbc329da0f36952f88bab061fcf84940c022e98"),
    ("README.md", "README.md", 522, 522,
     "1a91eeec81b16336261db45cc6b6814c331ceaf784ce820b2d86e72f8bb39e14"),
    ("config.json", "config.json", 1578, 1578,
     "dfa5713436ecb4616eaa576795c8d3efd1f03122031a1ad4973d0b6b7e7edfd3"),
    ("tokenizer_config.json", "tokenizer_config.json", 1340, 1340,
     "6f00514620aff01ba8b7291b2394e98daca5be264cb743805232d9ae27494b2a"),
    ("special_tokens_map.json", "special_tokens_map.json", 964, 964,
     "8c785abebea9ae3257b61681b4e6fd8365ceafde980c21970d001e834cf10835"),
)


def manifest():
    return {'schema': 'carr-p7-publisher-model-manifest/1', 'repo': REPO,
            'revision': REVISION, 'license': 'Apache-2.0',
            'license_evidence': {
                'base_repository': BASE_REPO, 'base_revision': BASE_REVISION,
                'base_card_sha256': BASE_CARD_SHA256,
                'base_declared_license': 'apache-2.0',
                'derivative_identifies_base': True,
                'derivative_own_license_declaration': None,
                'authority': 'First retained official base card at the immutable resolved revision; derivative card identifies that base.',
            },
            'metadata_provenance': json.loads(json.dumps(METADATA_PROVENANCE)),
            'graph_inspection_provenance': json.loads(json.dumps(GRAPH_INSPECTION_PROVENANCE)),
            'prospective_selection': json.loads(json.dumps(PROSPECTIVE_SELECTION)),
            'files': [dict(path=path, local=local, bytes=size, maximum_bytes=maximum, sha256=digest)
                      for path, local, size, maximum, digest in _FILES]}


def assert_sealed():
    record = manifest()
    provenance = record['metadata_provenance']
    valid = (type(BASE_REVISION) is str and re.fullmatch('[0-9a-f]{40}', BASE_REVISION)
        and type(BASE_CARD_SHA256) is str and re.fullmatch('[0-9a-f]{64}', BASE_CARD_SHA256)
        and type(provenance) is dict
        and type(provenance.get('source_commit')) is str
        and re.fullmatch('[0-9a-f]{40}', provenance['source_commit'])
        and type(provenance.get('attempt')) is int and provenance['attempt'] == 1
        and provenance.get('weights_acquired') is False
        and type(provenance.get('model_calls')) is int and provenance['model_calls'] == 0
        and type(provenance.get('run_id')) is int and provenance['run_id'] > 0
        and type(provenance.get('artifact_id')) is int and provenance['artifact_id'] > 0
        and all(type(provenance.get(key)) is str
                and re.fullmatch('[0-9a-f]{64}', provenance[key])
                for key in ('original_zip_sha256', 'original_receipt_sha256')))
    if not valid:
        raise ValueError('P7 publisher metadata is not sealed; no resource may be loaded.')
    for row in record['files']:
        if not (type(row['sha256']) is str and re.fullmatch('[0-9a-f]{64}', row['sha256'])
                and type(row['bytes']) is int and row['bytes'] > 0
                and type(row['maximum_bytes']) is int and row['bytes'] == row['maximum_bytes']):
            raise ValueError('P7 publisher resource bytes are not sealed; no resource may be loaded.')
    if (len(record['files']) != 6 or len({row['path'] for row in record['files']}) != 6
            or len({row['local'] for row in record['files']}) != 6
            or type(BUNDLE_BYTES) is not int
            or sum(row['bytes'] for row in record['files']) != BUNDLE_BYTES):
        raise ValueError('P7 publisher resource inventory is not sealed.')
    if manifest_identity() != _SEALED_MANIFEST_SHA256:
        raise ValueError('P7 resource and provenance identities differ from the first source freeze.')


def manifest_identity():
    return sha256(json.dumps(manifest(), sort_keys=True, ensure_ascii=False,
                             separators=(',', ':'), allow_nan=False).encode()).hexdigest()
