# Actual Zotero interchange qualification

This diagnostic runs the ordinary Resonance academic-library import/export
services and an actual, pinned Zotero desktop process. The small bootstrap is
loaded through Zotero's documented development-plugin mechanism in a newly
created profile. It is not a mock, a product plugin or a shipped dependency.

The supported integration under test is the existing RIS/CSL JSON bridge.
`docs/UNIVERSAL_SCOPE_V3_AUDIO_AGENT.md` allows the Zotero bridge and makes Word
optional; `docs/REUSE_DECISIONS_V2.md` prefers standard-format interchange when
it meets the task. This diagnostic never claims native Word COM or physical
keyboard/NVDA acceptance.

## Executed route

1. Import two synthetic original texts, one English and one Ukrainian, into the
   normal source library. Keep separate editions with the same title, exact
   quotations, source revisions, asset hashes and saved evidence anchors.
2. Export actual edition-linked bibliography records as RIS and CSL JSON. Keep
   private note sentinels and an unselected second workspace out of both files.
3. Start the genuine Zotero application with an empty isolated data directory.
   Its bundled RIS and CSL translators each import both editions into a native
   collection. Inspect the actual saved native item IDs, keys and metadata.
4. Generate RIS/CSL exports and a bibliography using Zotero's bundled APA style
   and citation processor. Shut down the application, then launch it again with
   the same isolated profile. Verify the durable native IDs, collection
   membership and fields; regenerate both exports and the bibliography.
5. Import all eight returned files through Resonance's ordinary controller into
   separate workspaces, reopen each, and compare the selected metadata exactly.
   Check that bibliography metadata does not invent a verified source link.
   Verify byte-identical originals, exact saved anchors and quote-copy output.

The publication date regression fixture at
`tests/research/fixtures/zotero-7.0.15-two-editions.json` is unmodified output from
Zotero 7.0.15's CSL translator in the synthetic Linux run on 2026-12-09. It exposed
an actual interoperability defect: Zotero exports numeric years as strings in
`issued.date-parts`. The official CSL input schema permits string/number date
parts. The importer now accepts bounded integer strings, preserves the existing
first-year warning for detailed dates, and continues to reject booleans,
fractions, malformed values and arbitrary text masquerading as a precise year.

## Running

Use a pinned Zotero 7.0.15 executable already acquired in a disposable diagnostic
directory. The driver requires a new work directory outside the source tree and
an unchanged committed `src` tree. It never searches for an existing profile.

```text
python scripts/qualify_zotero_interchange.py --zotero ABSOLUTE_ZOTERO_EXECUTABLE --work NEW_ABSOLUTE_TEST_DIRECTORY
```

The Windows workflow `res11-zotero-interchange.yml` downloads the exact official
Windows archive specified in `source-lock.json`, checks its SHA256 against the
primary winget manifest and verifies Authenticode. It extracts the archive
without running its installer. It installs only the repository's hash-locked
test/runtime dependencies into a temporary Python environment; Resonance itself
runs from source and remains uninstalled.

Before native execution, process-scoped outbound block rules cover both Python
executables and every extracted Zotero executable. The active rules and enabled
firewall profiles are verified before and after the two real native launches.
The original enabled states are recorded before enabling all three profiles for
the run. Cleanup removes only the owned rules, restores every original enabled
state, and verifies both operations before the Windows PASS receipt is written.
This is a verified firewall-policy
guard, not a packet-capture claim. The driver disables automatic Zotero sync,
updates, downloads and its local HTTP server; its profile, data and temporary
directories are all owned by this run.

`qualification.json` is written only after all native and product checks pass.
The Windows wrapper additionally emits `windows-qualification.json`, with the
exact candidate and qualification digest. The artifact includes native reports,
actual synthetic inputs/exports/bibliographies, process logs, acquisition
identity and before/after firewall receipts. Failures are retained as failures;
Word COM and physical keyboard/NVDA are explicitly `NOT_RUN`.

## Primary API and format sources

- [Zotero 7 developer guide](https://www.zotero.org/support/dev/zotero_7_for_developers)
- [Zotero plugin development and isolated profile proxy](https://www.zotero.org/support/dev/client_coding/plugin_development)
- [Zotero client JavaScript API](https://www.zotero.org/support/dev/client_coding/javascript_api)
- [Official CSL input schema](https://github.com/citation-style-language/schema/blob/master/schemas/input/csl-data.json)
- [Pinned Zotero 7.0.15 Windows manifest](https://github.com/microsoft/winget-pkgs/blob/master/manifests/d/DigitalScholar/Zotero/7.0.15/DigitalScholar.Zotero.installer.yaml)
