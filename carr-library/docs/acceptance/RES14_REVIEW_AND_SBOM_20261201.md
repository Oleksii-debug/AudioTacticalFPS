# RES-14 source evidence: full update review, profile publication and SBOM authority

Pinned integration checkpoint: d1949c9d9a46b9685c3991c0f008d9ca2872db95
Work branch at admission: resonance/cloud-handoff / 72e6a5c066e3ed791d8d97134aefd65510379d12

## Scope and reproducibility

- Full desktop review: preserve all normalized signed Release fields, recheck after metadata refresh before cache admission or transfer. Digest-only CLI/API remains a distinct compatibility path.
- Shared atomic state publication: retain final stage admission, descriptor ownership, and avoid post-commit staging cleanup. Profile JSON now uses this same primitive. If directory synchronization fails after publication, keep the prior credential for review rather than silently deleting it. If the result is ambiguous, do not delete the new credential while current settings reference it or cannot be read. Windows directory durability and actual Credential Manager remain separate gates.
- SBOM: retain the reviewed source bytes; require any supplied SHA-256 set to include the selected wheel, limit input to 4 MiB, and compare the retained SBOM to the expected bytes at both final inventory passes. Missing source hashes are not invented: exact selected wheel hashes remain in install.lock and the sealed bundle manifest.
- Data authorization: actual Ed25519 verification and controller contract, synthetic protected vault and no real library/audio/project/queue operations.

## Static source inventory at the checkpoint

| Record | Git blob | Result |
|---|---|---|
| windows-cp311.lock | 70203838a49053d37fb3f3edc79bcdf223a40f4b | 18 named pins |
| windows-sbom.cdx.json | 52c31012817f52405c8ebc3fe9b5eb1b820b8687 | 18 matching component versions; no dangling graph edges; 10 components omit both hashes and licenses |
| windows-semantic-cp311.lock | 0d0e0bce3e3d2ee5201729a93f5f624460a3c4e8 | 54 named pins |
| windows-semantic-sbom.cdx.json | a53bce3f32bfe70c5706cdd4b18656587f978355 | 54 matching component versions; no dangling graph edges; 46 components omit both hashes and licenses |
| trusted-client.lock | 6c4b48ac09572dc259d62d0d801057ab47c04583 | 6 named pins |
| trusted-client-dependencies.json | 64891aff3bdc46a7d92f26a7d620ec8c1ef8fbb7 | all 6 version/recorded wheel digest pairs match lock; 10 recorded license-file identities |

Core omissions: filelock, lxml, numpy, pillow, platformdirs, pypdf, pypdfium2, python-docx, typing-extensions, wxpython. These are source inventory omissions, not independent evidence that the actual wheels omit licenses. The dependency review and lock parity do not authorize redistribution or replace inspection of the exact selected wheel bytes and license members. The FFmpeg private-local source lock still records GPL-3.0-or-later; final corresponding-source and notice clearance is open.

## Test boundaries

Local component checks use complete verified trust source modules and packaging source, with supporting package projections; updater and credential store are synthetic except actual filesystem operations and Ed25519. The new signed TUF cases in test_updates.py require the exact optional trust dependencies; they were not run in the current Linux environment. Full repository pytest, actual TUF cryptography, OS-level network isolation, native Windows vault/rollback, native controls and NVDA, final application compilation/installation, and legal distribution qualification are NOT_RUN/OPEN. No production keys or private user materials.
