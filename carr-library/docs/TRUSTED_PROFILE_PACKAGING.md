# Packaging the current trusted-client profile

The configured-update host requires an offline bundle that explicitly declares its reviewed trusted-client dependencies. A generic bundle may contain the same wheels without declaring this capability. The installed host correctly refuses that incomplete profile.

The current packaging adapter is `packaging/add_trusted_client.py`. Run it after the generic Windows builder has created the complete source-bound Python/launcher bundle with the reviewed core/trusted union and matching CycloneDX inventory:

```powershell
python -I -B packaging/add_trusted_client.py --bundle path-to-generic-bundle --output path-to-new-trusted-bundle
```

Select a new destination outside the input bundle. The adapter performs no downloads, dependency resolution, installation or native execution.

It binds the current core lock, trusted lock, dependency review, generic builder and offline verifier to their reviewed source identities. The current target requires exactly 18 core and six trusted dependencies with three compatible overlaps: 21 dependency wheels plus one original application wheel. The additional core component is the reviewed `py3langid==0.4.0` OCR language detector. The sealed install lock, SBOM, source receipt, Windows wheel hashes and retained license members must agree. An immutable older baseline keeps its own 17-core/20-dependency inventory and its own source-bound adapter; the current target's counts are not imposed on that baseline.

Only after those checks does the adapter copy the declared original inventory, add the exact `trusted-client-dependencies.json` bytes and set `bundled_trusted_client: true`. It rechecks copied bytes, the original manifest and inputs, and verifies the new bundle. It preserves the application wheel, source commit/tree and application-source receipt.

Attach the existing reviewed native-runtime supplement to the resulting bundle, then use the existing standard setup builder. The source-bound configured-Apply workflow follows this sequence for both versions. It records the adapter's two packaging receipts separately from the actual installation, UI, backup, Apply and checked-restart results.

The application native diagnostic admits this known boolean flag only with its declared dependency evidence, Python and launcher. When selected, it actually imports the six trusted runtime modules inside the existing native-loader lifetime. Absent or false selection retains the ordinary core path. A successful import check does not assess production authority, signed protocol operation, NVDA or release clearance.

## Acceptance and baseline

The portable gate includes the complete trusted-profile tests and native diagnostic tests alongside the existing configured-update contracts. Synthetic ZIP/runtime fixtures are clearly separated from real Windows execution.

An older application whose native diagnostic rejects the new declaration cannot be modified inside an installed test to bypass that refusal. Preserve that baseline and its result. Select a new immutable source baseline containing the reviewed compatibility change, then build a distinct later target through the same source-verification, dependency, setup and installed-payload checks. Only an actual completed cycle qualifies that baseline-to-target update.
