# RES-11 integration delta qualification: aa8914b24 + e5f2ef4d

This directory preserves the actual completed **15-module, 235-pass, zero-failure,
zero-skip** source qualification on the local, nonpublished integration merge
`822a1628e42b68e0332fd4c224904f430b123f74`. This was not a GitHub virtual merge.

## Exact execution identity

- First parent: `aa8914b24f3632d20119edf0b10e7d30a018cdcc`
- Second parent: `e5f2ef4d2e4afc501a0e1905b7aa92cb41eda96f`
- Full tree: `8183b10f4abc4f0a29aedd12549fef2ab820e4ff`
- Production source tree: `08e43c58eb1dcfb58700fe389c6d5732445e9f8d`
- Actual strict runner exit: **0**
- Actual driver elapsed time: **27.8 seconds**
- Recorded final checkout status: **clean**, with unchanged HEAD.

The complete module list and exact argv/environment/interpreter identity are in
`suites.json` and `invocation.json`. The original runner log is preserved as
`strict-15.txt.gz`; its decompressed SHA256 is
`23f3ff3f6e208cc8535a9b651bdb5b3b130c6ab2a4a7646aec7928065c1d4232`.
The log contains all 15 actual JUnit-derived strict verdicts and the successful
required-suite summary. Temporary JUnit XML files themselves were not retained.

## Scope and recovery

This gate covered the concrete catalog-membership and thematic-source delta
after the earlier immutable 148-module integration qualification. It also ran
the selected-edition service/UI/CLI callers and bibliographic edition migration,
backup and interchange modules. It did not rerun all 148 suites and is not
Windows, screen-reader, audio or installed-product acceptance.

The execution environment became unavailable before the final tool result could
be collected. The initial status was therefore correctly recorded as
**NOT_COLLECTED**. After the executor returned, the completed `result.json`,
compressed full log and supporting receipts were recovered from persistent
workspace storage. Every original `files.json` size/hash, the invocation and
ordered suite-list hashes, every verdict, totals, exit status and exact recorded
merge identity were then checked against one another. The recovery audit is
`recovered-audit.json`. **No tests were rerun during this audit.**

The temporary checkout and uncompressed temporary spool were lost in the runtime
reset. Their pre/post execution identity remains in the original receipts.
`local-merge-objects.pack` preserves the local merge commit and its new Git tree
objects. A fresh temporary bare Git repository successfully indexed this pack
and recovered the exact commit, ordered parents, full tree and source tree; see
`pack-recovery-audit.json`. It can restore the exact local commit into a repository containing both
parent commits and their trees:

```sh
git fetch origin aa8914b24f3632d20119edf0b10e7d30a018cdcc e5f2ef4d2e4afc501a0e1905b7aa92cb41eda96f
git index-pack --stdin < local-merge-objects.pack
git cat-file -p 822a1628e42b68e0332fd4c224904f430b123f74
```

The pack SHA256 is
`c9ddcd1962de71d0c109e7cdd38c26e7ea410125759cc4946633e2293bae68c0`.
The original receipt `files.json` is preserved unchanged. Publication adds only
this explanation, the recovery audit and an outer publication manifest.
