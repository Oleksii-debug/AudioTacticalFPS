"""Frozen P8 local derivation, official metadata and exact first preparation identity.

This module does not access a network, import an inference engine or load a
resource. The two-file bundle is a locally verified derivation of the pinned
public author/publisher resources, not a claimed publisher-hosted new graph.
"""
from hashlib import sha256
import json
import re

OFFICIAL_REPO = 'Qwen/Qwen3-Reranker-0.6B'
OFFICIAL_REVISION = 'e61197ed45024b0ed8a2d74b80b4d909f1255473'
SOURCE_REPO = 'onnx-community/Qwen3-Reranker-0.6B-ONNX'
SOURCE_REVISION = '1d86c0cfd8b1c30a69ae213873bdf11d6cbc78b6'
GRAPH_LOCAL = 'model_no_yes.onnx'
BUNDLE_BYTES = 1075455672

PREPARATION_PROVENANCE = json.loads(r'''{
  "source_commit": "40ad8e881a4f6c08f2d55b03ad317209daf18045",
  "source_tree": "ef9c89eddb79ff5e7120505e619716c801b1828d",
  "run_id": 48481060941,
  "attempt": 1,
  "job_id": 148928493418,
  "receipt_index": {
    "path": "docs/release-control/evidence/plan6-first-p8-qwen3-preparation-20261209/preparation-receipt-index.json",
    "blob": "3d68240c21f4ece9bfd9927f0c12381cc955f799",
    "bytes": 13290,
    "sha256": "5f82540b34b06a4157989ce1dc5cbaaa0f8316ebe74ec37c82f8f42b93150c49"
  },
  "original_receipt": {
    "bytes": 7371805,
    "sha256": "3ba340f0725aa0292b3accee777de02965d9ccc031970d6b01a0d23a80acb894",
    "maximum_bytes": 16777216,
    "ordered_parts": 23
  },
  "derivation_source": {
    "script_path": "scripts/prepare_p8_qwen3_scoring_head.py",
    "script_blob": "ad049fe91cfc784cb6e513be3ed649a6877627c6",
    "script_bytes": 80565,
    "script_sha256": "27b79e59f3226cbe82f1b1c3c3ac88e5989d5e94f397a4d7fd0f963b0ef722ee",
    "workflow_blob": "dd03ca182cd04ec62bf7d0ff2691bb03220079a0",
    "workflow_sha256": "dc31ddd4a823378d26e6ef79378eb1da6d2a0bd823272094f2806438a7c23ee6"
  },
  "execution_status": "COMPLETE",
  "native_model_operator_executions": 0,
  "model_calls": 0,
  "quality_evaluations": 0,
  "quality_acceptance": "NOT_ASSESSED",
  "original_artifact": {
    "id": 16370626508,
    "name": "res11-p8-qwen3-resource-preparation-40ad8e881a4f6c08f2d55b03ad317209daf18045",
    "bytes": 1092824670,
    "sha256": "e3850c362802feca6bf4ec78e35ee51f42eb3d301637e0967afc98bba0db13f6",
    "zip_body_received_by_intake": false,
    "role": "First development CI transport only; not permanent public publisher identity"
  }
}''')

LICENSE_EVIDENCE = json.loads(r'''{
  "official_repository": "Qwen/Qwen3-Reranker-0.6B",
  "official_revision": "e61197ed45024b0ed8a2d74b80b4d909f1255473",
  "official_declared_license": "apache-2.0",
  "publisher_repository": "onnx-community/Qwen3-Reranker-0.6B-ONNX",
  "publisher_revision": "1d86c0cfd8b1c30a69ae213873bdf11d6cbc78b6",
  "publisher_declared_license": "apache-2.0",
  "publisher_declared_base_model": "Qwen/Qwen3-Reranker-0.6B",
  "official_card_sha256": "5bba8c734f6dd3ae48317b4139317e45a7fce48fc55e15670b23a0dd15492ab6",
  "publisher_card_sha256": "47f3712414f5b0419ce47d26443bc3956eafee75d77146e30e0ba417cff68a9c",
  "metadata_authority": "Exact immutable publisher Git/LFS identities and original byte hashes retained in the first preparation receipt; original metadata bodies are separately retained by development acquisition.",
  "tokenizer_bytes_identical_in_official_and_publisher": true
}''')

DERIVATION = json.loads(r'''{
  "source_repository": "onnx-community/Qwen3-Reranker-0.6B-ONNX",
  "source_revision": "1d86c0cfd8b1c30a69ae213873bdf11d6cbc78b6",
  "source_path": "onnx/model_quantized.onnx",
  "source_bytes": 1219344796,
  "source_sha256": "c9428382bb48bb31e01a6034647c86d6270761781735cafbf6d5cb4a396d0450",
  "derived_bytes": 1064033018,
  "derived_sha256": "2f17ea187d0313917a5ddc94cc06d3e567e8ff31c98240679d2c36f5019af604",
  "transformation": "Preserve original whole-hidden DynamicQuantizeLinear. Gather the last position after that quantizer; select only original no2152/yes9693 head columns with their original scales and zero points. Keep every unrelated node and initializer unchanged.",
  "unchanged_original_nodes": 8256,
  "changed_original_node_indices": [
    8254,
    8255
  ],
  "unchanged_initializers": 702,
  "original_inputs": 59,
  "derived_inputs": 59,
  "output": {
    "dtype": "float32",
    "name": "__res11_p8_no_yes__logits",
    "order": [
      "no",
      "yes"
    ],
    "score": "float64(yes)-float64(no)",
    "shape": [
      1,
      2
    ]
  },
  "quantization": "Original published quantization is preserved, including signed INT8 final head weights. No precision, scale, zero-point or optimization selection is performed by this scorer.",
  "cross_host_numeric_equivalence": "NOT_ESTABLISHED_BY_STRUCTURAL_TRANSFORM",
  "native_empty_cache_support": "MUST_BE_OBSERVED_IN_THE_FIRST_FROZEN_DEVELOPMENT_ATTEMPT"
}''')

METADATA_FILES = json.loads(r'''[
  {
    "local": "official-api.json",
    "path": "preparation/metadata/official-api.json",
    "bytes": 9408,
    "maximum_bytes": 9408,
    "sha256": "37a8ae20554cf1660f24c3b590a9b7b7e7f0b37ee3744bd01859bc3a9d7cc03c",
    "url": "https://huggingface.co/api/models/Qwen/Qwen3-Reranker-0.6B/revision/e61197ed45024b0ed8a2d74b80b4d909f1255473?blobs=true"
  },
  {
    "local": "publisher-api.json",
    "path": "preparation/metadata/publisher-api.json",
    "bytes": 7557,
    "maximum_bytes": 7557,
    "sha256": "a39e00bbb637c02ce8d474b9b16020b6bd9928611b44854987fe02e3a8a1827b",
    "url": "https://huggingface.co/api/models/onnx-community/Qwen3-Reranker-0.6B-ONNX/revision/1d86c0cfd8b1c30a69ae213873bdf11d6cbc78b6?blobs=true"
  },
  {
    "local": "official-README.md",
    "path": "preparation/metadata/official-README.md",
    "bytes": 14742,
    "maximum_bytes": 14742,
    "sha256": "5bba8c734f6dd3ae48317b4139317e45a7fce48fc55e15670b23a0dd15492ab6",
    "url": "https://huggingface.co/Qwen/Qwen3-Reranker-0.6B/resolve/e61197ed45024b0ed8a2d74b80b4d909f1255473/README.md",
    "git_blob": "b8bfdef6c3cd9297bf8f5965c87edbee65a444aa"
  },
  {
    "local": "official-config.json",
    "path": "preparation/metadata/official-config.json",
    "bytes": 727,
    "maximum_bytes": 727,
    "sha256": "d479c427a9ca5295218063d4f9aca4f297ab4ac27487cca7af42c84643d51ef0",
    "url": "https://huggingface.co/Qwen/Qwen3-Reranker-0.6B/resolve/e61197ed45024b0ed8a2d74b80b4d909f1255473/config.json",
    "git_blob": "39784456e9de7a06590f8a4a38760ac1fb38d65e"
  },
  {
    "local": "official-tokenizer_config.json",
    "path": "preparation/metadata/official-tokenizer_config.json",
    "bytes": 9706,
    "maximum_bytes": 9706,
    "sha256": "253153d0738ceb4c668d2eff957714dd2bea0b56de772a9fdccd96cbf517e6a0",
    "url": "https://huggingface.co/Qwen/Qwen3-Reranker-0.6B/resolve/e61197ed45024b0ed8a2d74b80b4d909f1255473/tokenizer_config.json",
    "git_blob": "7345216a0785dc7086e8c245b2a9d3896ce2b756"
  },
  {
    "local": "official-logit-config.json",
    "path": "preparation/metadata/official-logit-config.json",
    "bytes": 57,
    "maximum_bytes": 57,
    "sha256": "73e3156450564d8a98b7e47bcf5aace0f29600828b51937da545571e84db3ff3",
    "url": "https://huggingface.co/Qwen/Qwen3-Reranker-0.6B/resolve/e61197ed45024b0ed8a2d74b80b4d909f1255473/1_LogitScore/config.json",
    "git_blob": "d2c77fa4fc4e2bdba0fbd2caa97f7272f7c9e967"
  },
  {
    "local": "official-chat_template.jinja",
    "path": "preparation/metadata/official-chat_template.jinja",
    "bytes": 741,
    "maximum_bytes": 741,
    "sha256": "6f682162495ec5b39fd9005c01b6aa2a74669379fe967039f1e2cbbe8752369d",
    "url": "https://huggingface.co/Qwen/Qwen3-Reranker-0.6B/resolve/e61197ed45024b0ed8a2d74b80b4d909f1255473/chat_template.jinja",
    "git_blob": "63b97f268a9ddb9c6b34e6d7d8ef531d1fee9cf4"
  },
  {
    "local": "publisher-README.md",
    "path": "preparation/metadata/publisher-README.md",
    "bytes": 4321,
    "maximum_bytes": 4321,
    "sha256": "47f3712414f5b0419ce47d26443bc3956eafee75d77146e30e0ba417cff68a9c",
    "url": "https://huggingface.co/onnx-community/Qwen3-Reranker-0.6B-ONNX/resolve/1d86c0cfd8b1c30a69ae213873bdf11d6cbc78b6/README.md",
    "git_blob": "7a35042f3eef9d88c96a13acfedf2575f05a763a"
  },
  {
    "local": "publisher-config.json",
    "path": "preparation/metadata/publisher-config.json",
    "bytes": 1359,
    "maximum_bytes": 1359,
    "sha256": "ea7e71d263350d75f8fd0ad710328e96453be8ce2aa9dfe296000ee1366bb869",
    "url": "https://huggingface.co/onnx-community/Qwen3-Reranker-0.6B-ONNX/resolve/1d86c0cfd8b1c30a69ae213873bdf11d6cbc78b6/config.json",
    "git_blob": "c49f84be43e56d554bb361ec202c66cb092110a9"
  },
  {
    "local": "source-graph.lfs",
    "path": "preparation/metadata/source-graph.lfs",
    "bytes": 135,
    "maximum_bytes": 135,
    "sha256": "a2426d96e22c1b724510aaa9f72870d3fc4840af2ef3a259690295aa93ee841b",
    "url": "https://huggingface.co/onnx-community/Qwen3-Reranker-0.6B-ONNX/raw/1d86c0cfd8b1c30a69ae213873bdf11d6cbc78b6/onnx/model_quantized.onnx"
  },
  {
    "local": "official-tokenizer.lfs",
    "path": "preparation/metadata/official-tokenizer.lfs",
    "bytes": 133,
    "maximum_bytes": 133,
    "sha256": "9ec507f98e2a5da7ea342682b833d7283b4f0d7661692075ecb048aa083ee203",
    "url": "https://huggingface.co/Qwen/Qwen3-Reranker-0.6B/raw/e61197ed45024b0ed8a2d74b80b4d909f1255473/tokenizer.json"
  }
]''')

_FILES = json.loads(r'''[
  {
    "path": "preparation/resource/model_no_yes.onnx",
    "local": "model_no_yes.onnx",
    "bytes": 1064033018,
    "maximum_bytes": 1064033018,
    "sha256": "2f17ea187d0313917a5ddc94cc06d3e567e8ff31c98240679d2c36f5019af604"
  },
  {
    "path": "preparation/resource/tokenizer.json",
    "local": "tokenizer.json",
    "bytes": 11422654,
    "maximum_bytes": 11422654,
    "sha256": "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4"
  }
]''')

_GRAPH_CONTRACT = json.loads(r'''{
  "inputs": [
    {
      "name": "input_ids",
      "type": "tensor(int64)",
      "shape": [
        "batch_size",
        "sequence_length"
      ]
    },
    {
      "name": "attention_mask",
      "type": "tensor(int64)",
      "shape": [
        "batch_size",
        "past_sequence_length + sequence_length"
      ]
    },
    {
      "name": "position_ids",
      "type": "tensor(int64)",
      "shape": [
        "batch_size",
        "sequence_length"
      ]
    },
    {
      "name": "past_key_values.0.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.0.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.1.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.1.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.2.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.2.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.3.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.3.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.4.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.4.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.5.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.5.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.6.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.6.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.7.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.7.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.8.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.8.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.9.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.9.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.10.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.10.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.11.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.11.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.12.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.12.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.13.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.13.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.14.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.14.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.15.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.15.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.16.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.16.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.17.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.17.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.18.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.18.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.19.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.19.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.20.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.20.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.21.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.21.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.22.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.22.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.23.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.23.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.24.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.24.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.25.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.25.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.26.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.26.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.27.key",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    },
    {
      "name": "past_key_values.27.value",
      "type": "tensor(float)",
      "shape": [
        "batch_size",
        8,
        "past_sequence_length",
        128
      ]
    }
  ],
  "outputs": [
    {
      "name": "__res11_p8_no_yes__logits",
      "type": "tensor(float)",
      "shape": [
        1,
        2
      ]
    }
  ],
  "providers": [
    "CPUExecutionProvider"
  ]
}''')

_SEALED_MANIFEST_SHA256 = '08820d5a0ee83b4c1680d193e5f519db7666beaae76f671f9c965971fd625d14'


def graph_contract():
    return json.loads(json.dumps(_GRAPH_CONTRACT))


def manifest():
    return {
        'schema': 'carr-p8-derived-no-yes-model-manifest/1',
        'official_repository': OFFICIAL_REPO,
        'official_revision': OFFICIAL_REVISION,
        'license': 'Apache-2.0',
        'license_evidence': json.loads(json.dumps(LICENSE_EVIDENCE)),
        'preparation_provenance': json.loads(json.dumps(PREPARATION_PROVENANCE)),
        'derivation': json.loads(json.dumps(DERIVATION)),
        'metadata_files': json.loads(json.dumps(METADATA_FILES)),
        'files': json.loads(json.dumps(_FILES)),
        'graph_contract': graph_contract(),
        'resource_acquisition': 'Explicit prior acquisition or reproducible preparation only; runtime never downloads, transforms or chooses a resource.',
        'production_activation': False,
        'quality_acceptance': 'NOT_ASSESSED',
    }


def manifest_identity():
    return sha256(json.dumps(manifest(), sort_keys=True, ensure_ascii=False,
                             separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def assert_sealed():
    record = manifest()
    if manifest_identity() != _SEALED_MANIFEST_SHA256:
        raise ValueError('P8 resource and original provenance identities differ from the first source freeze.')
    rows = record['files']
    if (len(rows) != 2 or {row['local'] for row in rows} != {GRAPH_LOCAL, 'tokenizer.json'}
            or sum(row['bytes'] for row in rows) != BUNDLE_BYTES):
        raise ValueError('P8 local derived resource inventory is not sealed.')
    for row in rows + record['metadata_files']:
        if not (type(row['bytes']) is int and row['bytes'] > 0
                and type(row['maximum_bytes']) is int and row['maximum_bytes'] == row['bytes']
                and type(row['sha256']) is str and re.fullmatch('[0-9a-f]{64}', row['sha256'])):
            raise ValueError('P8 exact original byte identities are not sealed.')
    proof = record['preparation_provenance']
    if (proof['attempt'] != 1 or proof['execution_status'] != 'COMPLETE'
            or any(type(proof[key]) is not int or proof[key] != 0
                   for key in ('model_calls', 'native_model_operator_executions', 'quality_evaluations'))
            or proof['quality_acceptance'] != 'NOT_ASSESSED'
            or record['license_evidence']['official_declared_license'] != 'apache-2.0'
            or record['license_evidence']['publisher_declared_license'] != 'apache-2.0'):
        raise ValueError('P8 preparation or license provenance is not the original zero-inference receipt.')
