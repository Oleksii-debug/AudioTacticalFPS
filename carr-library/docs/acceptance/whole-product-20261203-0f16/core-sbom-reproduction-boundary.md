# Complete Windows delivery: SBOM and reproducible core boundary

STATUS: DONE — source correction and independent review only.
Actual final Windows execution and byte-identical core reconstruction remain required.

The ordinary installer includes the reviewed FULL profile of 55 dependencies and the separately admitted code-only Spylls component. The builder has always extended the base CycloneDX inventory with that component. A later delivery assertion incorrectly compared the sealed extended inventory with the unextended source file, which would reject a correctly built product.

The delivery gate now reuses the existing canonical operations: load and validate the pinned base inventory, admit the exact Spylls wheel with spellcheck_snapshot, then derive spellcheck_sbom_bytes. It compares the resulting SHA-256 with both the sealed manifest and the actual inventory bytes. The base 55 components, optional component pin, license notices, payload restrictions and all native acceptance assertions remain required.

Both final delivery receipts now record runtime_sbom_sha256, base_runtime_sbom_sha256, base_runtime_components, sealed_runtime_components and spellcheck_wheel_sha256. Their expected values derive from the reviewed source and admitted component, not from an artifact's own untrusted declarations.

Both Windows core-build jobs set SOURCE_DATE_EPOCH=0 so that first-party wheel ZIP timestamps do not depend on checkout or build time. This alone is not proof of reproducibility. A private component qualification job may reconstruct the public core only from the same source and exact build recipe, on Windows, with the same pinned inputs and serialization. Its freshly built bundle-manifest.json must match the observed qualified public core manifest hash before installation or private inference. A mismatch is a failure to reproduce that core; it must not be accepted by changing the expected hash.

This boundary applies to the sealed CORE. The Inno Setup executable is not claimed to be reproducible. The final public EXE still needs its own actual install, ordinary launch, repair, uninstall, data-preservation, voice and NVDA receipts bound to the exact core. Source-host private inference is not an installed-product result.

Independent delta review: Git blob 8e2f8ef9b61ea086c2576bac2fdfd1cfd528a4ac, against workflow 19dbfe1bc7c9c076a3b6eec7ea5f7f1fc1c86ab5.
Reviewed corrected workflow: 19f86baa2b62870d8fb81f2b74744ba7141dd23d.
Canonical builder: 04244a04b55daea3953e269b4a2e5863e20ce3ed.
The correction changes the delivery workflow and this bounded completion record. Application code, tests, existing native gates and timeout limits are unchanged.
