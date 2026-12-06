# RES08 and managed source preparation — INACTIVE_PREPARATION

This documentation-only checkpoint preserves original preparation bytes. Its sole parent is C6 `eabf8f98031e3eca6972e3e5009941704841f6f3`, whose root tree is `b64c6925f5956ea38ed20ac24a1da4029d32c2e8` and product subtree is `d3fc51d5f6067302277bd42b517cf65fa51c9366`. It does not elect or activate a source or owner. Publication adds no release or election gate.

## Original evidence

`source-preparation-originals.tar.gz` contains deterministic, byte-preserving copies of the generator, current assembler and its two earlier copies, preparation receipts and logs, actual primary metadata, the unbound 14-path packet for `7ea3e1df0c6a638552429842d634899adf1054ad`, all eight RapidFuzz preparation files, the coordinator's 13/14/15-path maps, and the original metadata qualification archive with its manifest. `hash-manifest.json` records every original location, length, SHA-256 and Git blob identity. The archive uses sorted names, zero timestamps, fixed file modes and gzip timestamp zero.

The embedded metadata archive remains exactly `b5203e2c71956ecad56bb63bb517f8ac58a9e140df6d73cd11a0593ddfef78ec`, with all 29 members. It retains the initial failed execution caused by an incomplete dependency copy and the subsequent complete-input execution. The latter existing receipt records 28 whole-module parent cases and 45 successful subtests. This checkpoint performed no new qualification.

## Scope and limits

The immutable `7ea3` packet describes the earlier 14-path composition. It was never activated. Both previous collection bindings were removed, and no new collection, controls or proof are claimed for that packet. Do not treat it as the final 15-path successor packet.

The current assembler adds only the exact fifteenth path `.github/scripts/carr_windows_full_bundle.ps1`; its full inverse preserves the earlier assembler, and the generator remains unchanged at SHA-256 `44db51abc03f99556f20e90d06e44085cc6d8bec0052de035e96596c85c889cf`. The two RapidFuzz amendments prepare the already-pinned version in the existing source and offline installed test environments. C6 contains the actual installed-preparation change. A later source join and any further elected correction are outside this checkpoint.

No source or owner ref was changed by this publication. No workflow, runtime or test file was changed by the documentation commit. No collection, generator execution, source binder, freezer or native workflow was started to create this checkpoint. This is not a native PASS, final product acceptance, owner activation or user-delivery artifact.

## Recovery

Verify the outer archive against `hash-manifest.json`, then extract it into a new owned directory. Verify each member before use. The original source SHA and phase recorded in each receipt remain authoritative; collection results must never be reassigned to a newer source.
