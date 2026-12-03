# Exact ACE loaded-value source contracts

Run **47227865126** at workflow `b3330312123acf95db3007981b472602024b1aa5` completed the same 25 dependency-free file and byte contracts on Ubuntu 24.04 / Python 3.11.18 and Windows 2022 / Python 3.11.9. Both jobs passed all 25, with no failure, error, skip, expected failure, or unexpected success.

The helper is the separately source-reviewed `1dd1686ffcf21b71c1d77a83c70cde2cbd4cae29` version. The tests include actual same-size file replacement/mutation and the frozen-metadata negative that requires an unbuffered reread of the same held descriptor to detect changed bytes. They also cover exact finite BF16 bit widening and bounded comparison against inert file-backed tensor-shaped fixtures.

The six original retained records below are preserved byte-for-byte. `acceptance.json` records their independently rechecked lengths and SHA256, both job identifiers, and exact source identities. These records do not establish that any real model parameter equals its checkpoint. The six real CPU tensor cases, original model initialization, loaded-model value comparison, generation, and musical quality remain unexecuted or unattested in this evidence.

- Linux job: `144686846754`; raw records in `linux/`.
- Windows job: `144686847103`; raw records in `windows/`.

The earlier shift-3 comparison remains a separate near-silence result, not a cure or musical qualification.
