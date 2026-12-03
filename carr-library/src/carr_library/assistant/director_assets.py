"""Pinned owner-local Qwen inputs, reusing the qualified local director model.

The Windows CPU runtime is the b6000 sibling of the already qualified Linux
runtime. Acquisition does not establish Windows inference or model quality.
"""
MODEL_ID = 'qwen2.5-7b-instruct-q4_k_m'
MODEL_REPOSITORY = 'Qwen/Qwen2.5-7B-Instruct-GGUF'
MODEL_REVISION = '293ca9a10157b0e5fc5cb32af8b636a88bede891'
RUNTIME_REVISION = '4762ad7316dcdec20016ab5985fb46a27902204d'
RUNTIME = {
    'path': 'downloads/llama-runtime.zip',
    'url': 'https://github.com/ggml-org/llama.cpp/releases/download/b6000/llama-b6000-bin-win-cpu-x64.zip',
    'bytes': 14374025,
    'sha256': 'b32ae2698268562f951c983cac8333607b9d5b546de17fd800a02fbc58b06b6d',
}
MODEL_FILES = (
    ('qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf', 3993201344,
     'dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db'),
    ('qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf', 689872288,
     '539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a'),
)
NOTICE = (
    'Resonance owner-local Qwen director\n'
    'Model: Qwen/Qwen2.5-7B-Instruct-GGUF\n'
    'Revision: ' + MODEL_REVISION + '\n'
    'Model license: Apache-2.0, https://www.apache.org/licenses/LICENSE-2.0\n'
    'Model source: https://huggingface.co/' + MODEL_REPOSITORY + '/tree/' + MODEL_REVISION + '\n'
    'Runtime: llama.cpp b6000, MIT\n'
    'Runtime source and license: https://github.com/ggml-org/llama.cpp/tree/' + RUNTIME_REVISION + '\n'
    'All original runtime archive files and notices are retained.\n'
    'Setup installs public assets locally. It sends no documents or selected text.\n'
    'Generated plans require review before the existing application executor runs them.\n'
)
