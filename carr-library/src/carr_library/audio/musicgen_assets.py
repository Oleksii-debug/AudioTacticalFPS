"""Fixed MusicGen model inputs and the reviewed Windows runtime release.

The runtime identity is filled only from the successful native pack receipt.
No user-supplied sidecar, branch URL or environment variable is trust authority.
"""
AUDIOCRAFT_REVISION = "896ec7c47f5e5d1e5aa1e4b260c4405328bf009d"
MODEL_REVISION = "4c8334b02c6ec4e8664a91979669a501ec497792"
T5_REVISION = "a9723ea7f1b39c1eae772870f3b547bf6ef7e6c1"
GIB = 1024**3
ASSETS = (
    ("facebook/musicgen-small", MODEL_REVISION, "state_dict.bin", "state_dict.bin",
     840843863, "830fe5771e2835cbd305f3ffdda22d3ff38718fbbe8274bd19dc203265de7244"),
    ("facebook/musicgen-small", MODEL_REVISION, "compression_state_dict.bin", "compression_state_dict.bin",
     236001935, "37d256b525d4117f8bbf790ab448a8e9f4746cd401900fe1ae72e154b1513a30"),
    ("google-t5/t5-base", T5_REVISION, "model.safetensors", "t5/model.safetensors",
     891646390, "a90903540cc02cbeb7ff9f823f1a80eb778c7e22426a0e620b01c77a5ec8f5b4"),
    ("google-t5/t5-base", T5_REVISION, "config.json", "t5/config.json",
     1208, "46dd7cb62d29c81fb551e0ef1ea274c24a46ba441eeb948897706252933df033"),
    ("google-t5/t5-base", T5_REVISION, "spiece.model", "t5/spiece.model",
     791656, "d60acb128cf7b7f2536e8f38a5b18a05535c9e14c7a355904270e15b0945ea86"),
    ("google-t5/t5-base", T5_REVISION, "tokenizer.json", "t5/tokenizer.json",
     1389353, "d2acde0d8d71dd30a711834b07781b9c89feaac33fd332f60507699282740066"),
)


# Exact retained native component from successful Windows run 47083884069.
WINDOWS_RUNTIME = {
    "archive_sha256": "375ae824c2ad7ca97488f4286403e07101de754524e47bfeacd1a49f39b921d3",
    "archive_bytes": 738210079,
    "manifest_sha256": "eb84be824fe6976016cdda310e8acf6c1ebbd1940710d9bc084e37972a098b00",
    "source_commit": "9a31f57fd68ca2f1bf777e18b9bf295df2e6bfd3",
    "workflow_run_id": 47083884069,
    "files": 32764,
    "unpacked_bytes": 2441528207
}
