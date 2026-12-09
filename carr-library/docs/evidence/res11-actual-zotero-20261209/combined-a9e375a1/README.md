# Published combined source: actual Zotero confirmation

**PASS — 2026-12-09, 13:23:57–13:24:58 UTC.** This is a new complete run on
published remote commit `a9e375a1e44e4acad56d59e4287eb54d3bb54c83`, directly
above `03de044bc54a322474a51effc408603d089c7d8c` (#3645). It preserves that
parent's academic import implementation and native qualification helpers and
adds bounded numeric-string date support to the existing citation renderer.
It does not rely on transferring the earlier run between different parser
implementations.

The [unchanged actual receipt](report.json) embeds the commit, source tree
`3fd915902913b3689e25d82a44dd9b34a9916797`, Python version and runner SHA-256
`e3f56e73c4f321cd6c70d3020f389f727b6ae0afaeced08d12a6f1eef734ef1e`. The
runner requires committed source and checks the same identity again before
declaring success. [Provenance](provenance.json) records runtime and component
hashes. The files in this directory are evidence-only additions; none changes
the tested runtime source or runner.

The actual official Zotero 10.0.10 process completed both input routes (RIS and
CSL JSON) and both return formats before and after the product's backup and
restore. Both editions, Unicode title/author, year, private-note exclusions,
standalone returned references and preserved source authority passed. The
metadata revision exercise kept two original source assets and three saved
historical/current evidence records. The original library and external source
paths were absent before restore into a fresh Unicode path.

There were two new synthetic profiles, four actual launches, twelve export-byte
comparisons after process restart, eight complete return imports/reopens and
four actual passive Word formatting child processes. Each Zotero launch passed
the additional process-local outbound-restriction probes. Full details and
boundaries remain in the [original method description](../README.md).

[Exact exchange payloads](exchange-payloads.json) contain 24 reconstructable
UTF-8 inputs/replies with hashes and byte counts. [Runtime excerpts](runtime-log-excerpts.txt)
record the actual API/Connector calls and startup/restart events; the raw-log
hashes are retained in provenance. [Console output](run.log) records the two
successful phases. [JUnit](date-regressions.xml) confirms **68 passed**, with
no failures, errors or skips, for the parent's
`test_res11_zotero_date_interchange.py` and the added `test_zotero_csl_dates.py`.

Generic catalog edition-normalization failures remain explicitly visible in
the receipt. They are not counted as successful typed-book round trips. This
run uses exact unpaginated text sources and does not claim printed-page
verification or native Microsoft Word automation. Word is optional under the
original V3-08 bridge alternative. The receipt therefore leaves whole D13-B
acceptance to the canonical combined review instead of inventing an Office
prerequisite.
