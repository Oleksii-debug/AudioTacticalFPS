# Original source140 setup refusal

Run 47229998337 at control fe7a4799fa2f99678d1c4439e475e93e52d529cb failed in Set up job on both platforms, before checkout, source compilation or any test execution. Linux job 144694256288 and Windows job 144694256835 both report the unresolved action `actions/checkout@3d3c42e5aac5ba805825da76410c181403ba90b1`.

The control generator incorrectly replaced the substring 127 inside the existing checkout SHA while changing the displayed case count. The correction restores exactly both occurrences to the independently fetched immutable action commit `3d3c42e5aac5ba805825da76410c181273ba90b1`. The driver, manifest, product e327, every one of the 140 required cases, all other action pins, budgets, trigger and optional-artifact policy are unchanged.

Both complete original primary logs retain their original BOM and LF/CRLF bytes. Source140 and native outcomes remain NOT_RUN; this is no test or product failure verdict.

- linux: 1900 UTF-8 bytes; SHA256 382b5491806db0d722d2eb2b54ea1a8d20e668c38ae879df5791217f6f472320.
- windows: 1963 UTF-8 bytes; SHA256 8ebd0a25cd835c9e4a749c350c2632968e4064950d9ee4d0a29bca351d1806fb.
