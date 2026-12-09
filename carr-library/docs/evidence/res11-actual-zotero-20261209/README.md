# Actual Zotero exchange, restart and restored source evidence

The [combined-source confirmation](combined-a9e375a1/README.md) repeats this
actual runtime qualification on published commit
`a9e375a1e44e4acad56d59e4287eb54d3bb54c83`, retaining the existing academic
import fix from #3645 and adding the citation-rendering fix. It passed on
2026-12-09, 13:23:57–13:24:58 UTC, with the exact source identity embedded in
the receipt. Both date regression modules also passed all 68 cases on that
published commit. The original independent run below remains unchanged.

**Scoped result: PASS.** On 2026-12-09, 13:09:34–13:10:37 UTC, the official
Zotero 10.0.10 Linux desktop application imported and exported two explicitly
typed book editions before and after a real Resonance backup/restore. This
independent run used fresh synthetic profiles, the real Connector import route
and real local API export translators. It did not use a mock Zotero service.

The immutable [report](report.json) records the observed results. The
[provenance](provenance.json) pins the tested source, component hashes, runtime
archive, harness hash, test results and three corrected harness-development
failures. [Exchange payloads](exchange-payloads.json) retain the exact UTF-8 bytes
of 24 inputs/replies with SHA-256 and byte counts. The JSON string can be encoded
as UTF-8 to reconstruct each file, including its original CRLF characters.
[Runtime log excerpts](runtime-log-excerpts.txt) identify the actual listeners,
Connector/API requests, translator initialization and database integrity checks.
Full raw-log hashes are retained in provenance; full application profiles,
third-party binaries and private library databases are not committed.

## What ran

| Check | Observed result |
| --- | --- |
| Runtime | Zotero 10.0.10, BuildID `20261204171223`, official Linux archive |
| Profiles | Two new synthetic-only profiles; each launched twice |
| Editions | Same Unicode title and author; `Перше` and `Друге`, each a distinct source and reference |
| Initial exchange | Resonance typed-book RIS and CSL JSON → actual Zotero → both RIS and CSL JSON → ordinary AcademicController import and reopen |
| Updated exchange | First source metadata changes to `Третє, виправлене`; its academic reference changes to year 2027; restored exports repeat the real exchange |
| Durable imports | Eight complete return imports, each retaining two distinct book references, title, author display, edition and year |
| Zotero persistence | Eight initial and four restored export payloads remain byte-identical after owned-process termination and restart |
| Citation rendering | Four actual pinned citeproc-js runs accept Zotero numeric-string years and render both edition labels |
| Passive Word transport | Four actual fixed Word formatting child processes accept the unmodified Zotero CSL records; native Microsoft Word was not run |
| Source preservation | Two original asset hashes and three authenticated historical/current saved-evidence records remain unchanged across exchange and restore |
| Restore independence | Original library directory and external original files were renamed out of the original paths before restoring into a fresh Unicode path |
| Authority | Returned external item IDs create no source links; transient search tokens are rejected after reopen; durable notebook evidence reauthenticates successfully |
| Privacy | Private-note marker, original source text markers, private root path and original asset hashes are absent from every exchanged payload |
| Scope separation | Independent workspace remains empty |

The synthetic sources are exact UTF-8 text with logical segment locators. This
run does not claim verification of printed PDF page labels, an installed
Resonance application, screen-reader interaction or native Word insertion,
refresh and document reopening. `verified: false` in a recorded logical locator
means no printed-page authority was asserted; the saved quotation still passes
the application's retained-source authentication.

The frozen report's D13-B line records an incorrect native-Word prerequisite
inherited when this run was prepared. It is superseded by the
[original V3-08 acceptance](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/c03bda07538abcb40fefd5f7d52c33bffacfab98/carr-library/docs/UNIVERSAL_SCOPE_V3_AUDIO_AGENT.md),
which permits a Zotero bridge and states: "Word optional; no Office account
required for offline core." Native Word remains accurately recorded as
`NOT_RUN`; it is not a blanket prerequisite for that bridge alternative.
The measured results and all original report bytes are retained. The published
runner corrects this interpretation and now embeds its source identity, so its
file hash differs from the original runner pinned in `provenance.json`.
Full Plan 6 acceptance belongs to the canonical combined evidence review.

## Product defect reproduced and fixed

Real Zotero exported `issued: {"date-parts": [["2026"]]}`. Both unmodified
raw-output regression fixtures failed the receiver's import preview before the
fix with `CSL reference 1: Invalid CSL date-parts.`. The CSL 1.0.2 input schema
permits string date components. The fix admits bounded ASCII integer strings
while preserving the supplied spelling. The citation renderer continues to
reject invalid ranges and impossible calendar dates before starting its
JavaScript runtime. Academic import continues its existing first-year-only
profile and warns when it discards month/day or range detail; it does not claim
full calendar validation of the discarded components.

The original source test run passed **187** academic/citation regressions,
edition/metadata checks and academic end-to-end cases. A separate existing
passive Word transport suite passed **28** tests. These are source checks,
separate from the actual Zotero application run documented here.

## Generic catalog mapping remains limited

The diagnostic exercised the existing generic catalog exporter as well. Zotero
mapped its `GEN` RIS records to journal articles, keeping the edition only in
its extra/note representation. Its generic `document` CSL import omitted the
edition. Neither path returned an actual CSL `edition` field. Both mismatches
are explicitly recorded as `FAIL_EDITION_MAPPING`; they are not counted as
successful edition round trips.

The passing route is the already available academic bibliography with an
explicit `book` type and publication edition. The catalog has no publication
type field, so this change does not invent a book type for unknown sources or
replace missing edition metadata with unrelated fields. Author display names
survive both routes; RIS may parse them into personal-name parts, while CSL
literal names stay literal, so formatted author initials can differ.

## Runtime isolation and restart semantics

Zotero ran headlessly with its own new profile and data directory. Sync, update
and telemetry preferences were disabled. An additional process-local seccomp
filter denied outbound `connect` calls and IPv4/IPv6 datagram/raw creation;
IPv4/IPv6 datagram and TCP-connect probes returned `EPERM` on all four launches.
The incoming HTTP server listened only on `127.0.0.1`. Zotero still attempted
background retraction-list requests, which failed; this evidence does not claim
that the application made zero network attempts. No account or API key was used.

Restart means SIGTERM of the owned process group followed by starting the same
synthetic profile. It does not mean a graceful user-interface close. Zotero
reported an unclean prior session, checked its database and reported integrity
OK. Every queried export remained byte-identical. The harness waits for the
official `/connector/getTranslators` readiness response because the local API
can start answering before export translators have initialized.

## Reproduce

Obtain the official runtime archive listed in provenance and extract it into a
temporary directory. Run from `carr-library` with the declared academic/test
dependencies, without installing Resonance. The output path must not exist:

```bash
PYTHONPATH=src:. python scripts/qualify_res11_actual_zotero.py \
  --zotero-binary /absolute/path/Zotero_linux-x86_64/zotero-bin \
  --output /absolute/path/new-zotero-qualification
```

The Linux host must provide `libseccomp.so.2`; inability to apply or verify the
additional outbound restrictions stops the run. All content is authored by the
harness, all created workspaces are isolated, and all database changes use
ordinary application services/controllers. No application source is patched at
runtime and no database rows or exchange replies are injected.

## Primary interface references

- [Official Zotero archive](https://download.zotero.org/client/release/10.0.10/Zotero-10.0.10_linux-x86_64.tar.xz)
- [Zotero Connector HTTP server](https://www.zotero.org/support/dev/client_coding/connector_http_server)
- [Zotero local API](https://www.zotero.org/support/dev/web_api/v3/local_api)
- [CSL 1.0.2 input schema](https://github.com/citation-style-language/schema/blob/v1.0.2/schemas/input/csl-data.json)

The exact desktop implementation of the Connector and local API was also read
from this runtime's bundled `app/omni.ja` when preparing the runner.
