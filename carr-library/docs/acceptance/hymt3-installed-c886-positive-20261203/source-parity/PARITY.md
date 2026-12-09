# Shared-code scope: final private delivery and public installed Hy-MT3

**Source comparison passed. Runtime acceptance remains the responsibility of each actual run.** The public Hy-MT3 qualification and final private transfer producer use the same application commit `7244551aecb0d0bb32792c63ffa5f1738a0d3a4c`, tree `0c6388b7b069b8ae7b3dc1cf812ad5dcd5a988d0`. This comparison added no test, installation, model/runtime acquisition or inference execution.

The public control is `c886e7021527d247d87379931fcc353375005c1e`, run `47211456501`, job `144629650850`. The private control is `7ccb5b8b805f285a0708dce94bf551de76d05d6b`, run `47211466572`, job `144629687054`. Both runs were still pending final acceptance when this source comparison was prepared.

## Verified common inputs

| Component | Shared binding and verification |
| --- | --- |
| Application source | The same complete 3,767-file Git tree, including 525 files below `src/carr_library`. No application source substitution is part of either control. |
| Installed first-party Python | Exactly 471 declared Python files: 456 in `carr_library` and 15 in `bootstrap`. The shared `ci_check.INSTALLED_IDENTITY` checks the complete declared inventory, byte hashes and installed origins. This count does not mean 471 files inside `carr_library` alone. |
| Bundle builder | `build_windows_bundle.py`, Git blob `eada9b0ab42a23536e718f43d3b6e5a1cad14cdb`. Both calls provide the actual application wheel, the base wheelhouse, dependency lock, SBOM, Python archive and full source commit. |
| Wheel/source admission | The same `source_wheel.py`, Git blob `8e74ae23a7f299824dcee67c326580738be98651`, compares actual wheel package payloads with committed Git objects and the explicit package recipe, checks RECORD/metadata/entry points and rejects undeclared payloads. The bundle seals the returned wheel digest and `application-source.json`. |
| Base dependencies | The same 55-pin `windows-semantic-cp311.lock`, blob `1179b719c5e61dd8098ffe353d3160ddc5599b8e`, SHA256 `85d04bb4ae6ffbb7f34e2fc0ae9c96467a11ed78a07c9a2cd9a9797903e680d7`. Both acquire only admitted binary wheels with `--no-deps --require-hashes`. The builder requires one admitted wheel per base dependency and a complete wheelhouse. |
| Base SBOM | `windows-semantic-sbom.cdx.json`, blob `a48f8fc90f7b2a42cac79c7ac88b9f59a7a91415`, SHA256 `3a20c90221460285c7e0a8a4bbd5a753c528936e4eb85c96500d6d6d19d65cc9`. The private transfer deliberately adds its separately admitted spelling component to this base SBOM. |
| Physical Python | The same `windows-python.json`, blob `3945fc762a831fcf59c66a5f8afe88f7fef6c97a`: Windows x64 CPython 3.11.18, standalone release `20261110`, archive SHA256 `f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f`. |
| Actual installer | The same `install_windows.py`, blob `cf4c47db526c68b820ea7630cb9ecaa3b55db9f8`, creates a fresh bundle-local `.venv` from the sealed wheelhouse. Both execute the installed application and require completion of the real installation. |
| Hy setup and protocol | `setup_local_translation.py` blob `279adfef1273ae235ee08fec734e109b2f327541`; protocol blob `8e887a131e31d5dbad5132fcbb347581dff99cf2`; bridge blob `4e96c1818275c7ad42d127f2b9cc6b63f106b9cc`. The builder always copies these exact components, the fixed CMD entry points, notices and guides into either bundle. |
| Hy model/runtime contract | The same setup lock blob `66ab06fcd18ba7bf1c7f7a0e28a9b86744b55a04` selects family `hy-mt3-7b-q8_0-llama-cpu-1`, the official 8,725,748,608-byte Q8 model and the 25,288,075-byte b12774 native archive, plus three original notices. Original hashes, ownership, resource limits and explicit acquisition consent remain in the shipped helper. |

All listed local source bytes were independently hashed back to the exact 724455 Git tree. The 55 dependency count and 456+15 declared Python inventory were derived from the actual lock and package declarations. Full byte hashes are retained in `verified-inputs.json`.

## Deliberate payload and execution differences

The final private transfer is built with approved MiniLM, OCR and corresponding source, the native application launcher and a separate spelling wheel. Its final transferable core omits the private Microsoft runtime and bundled FFmpeg payload used by an earlier full-native qualification copy. The unchanged delivery publisher checks the final Application/Sources archive pair; the private workflow extracts precisely that pair into a fresh recipient and installs that extracted payload. It then verifies the original archives and complete sealed contents again.

The public Hy run builds a new minimal bundle with the same first-party source, 55 base dependencies and physical Python archive. Its admission explicitly rejects bundled MiniLM, OCR, native application launcher, private native runtime and FFmpeg. It installs this independent bundle once, runs the exact shipped translator setup against the five pinned originals, and invokes the ordinary installed TranslationService probe under the declared offline firewall. Public evidence is bounded text only; no delivery ZIP is transferred by this run.

Both use the same shipped system-prerequisite helper and require the actual registered Microsoft runtime. The CI-only prerequisite preparation is distinct from an end user's fresh-machine licence/UAC interaction; neither comparison claims that interaction was exercised.

The application wheels are built independently. Their ZIP timestamps, outer wheel hashes and bundle manifests are not assumed identical across the two jobs. The supported equality is the exact committed application payload, declared installed Python bytes and shared packaging/dependency/helper contracts. The private spelling SBOM and optional payloads intentionally produce different complete bundle inventories.

## What a completed public Hy result can establish

A successful public run can establish actual source-built installed EN/UK translation on the same shipped translation code: the complete original documents, schema6 chunking, one accepted request before pause, reopening and resumption, all six exports per direction, before/after source and installed identities, and settled native ownership. It does not establish that the Hy probe executed inside the private ZIP recipient. That distinction must remain in the final acceptance summary.

The existing 96-case language review remains a separate machine-draft acceptance with mandatory user review guidance and retained known errors. This long-flow run does not repeat that corpus or widen the linguistic claim. Final acceptance must attach each job's actual outcome and original receipts; this source comparison alone cannot mark either run successful.
