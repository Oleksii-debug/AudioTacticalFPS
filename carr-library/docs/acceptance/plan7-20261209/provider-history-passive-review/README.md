# Passive provider-history recovery: independent closure

This review adopts the existing canonical implementation at `d4f571db555bc78ec5dcc71bb1cd41c4014ac44d`; it does not introduce another producer, ledger, result directory, UI or workflow.

## Result

Four complete source modules passed: 4 passive-history cases, 25 provider-job cases, 11 full-backup cases and 2 additional passive restored-history cases. Total: **42 PASS, 0 FAIL, 0 SKIP** under Linux CPython 3.12.16 / pytest 9.0.2. The existing actual `exit77` reservation/backup case passed. This is source and actual local storage/process evidence; it does not claim Windows/native speech, live vendor quality, model execution, installation or whole Plan 7 completion.

The two added cases cover RESERVED and UNCERTAIN histories through live read, actual full backup, independent restore, passive read, rebackup and a second independent restore. Live reads use actual read-only SQLite and preserve ledger bytes. Restored reads prohibit both BudgetLedger construction and any SQLite connection, preserve all saved history bytes and create no ledger. Explicit preparation retains its existing initialization behavior.

The original demonstrated empty-read failure remains in `provider-history-passive-review.json`; it is not overwritten or relabeled. The immutable test-only donor `5855e95195db67be4d0721884a30757f8b55a00c` adds only `carr-library/tests/storage/test_provider_history_passive_restore.py` atop the adopted owner. Its exact patch and metadata are retained here. The common producer owner has the original handoff in #3682 comment 7557859024. Receiving that test does not require another product implementation or unchanged native/model replay.

## Primary evidence

- `provider-history-passive-closure.json`: executed module counts and exact product/test/log identities; SHA256 `023105920e4ae9c791be2bed1b04f094855735e3f40c0235cfb2234c852abba5`.
- `provider-history-passive-strict.log`: complete primary strict-runner output, SHA256 `addbb917d0a2bf10551b5a93ac840b8bdf5ee49749270fc9505bbba73e92c89c`.
- `provider-history-passive-source-inventories.tar.xz`: byte-exact before/after inventories and the executed runner recipe, SHA256 `c6dbb7b70b0955917d632d7daaab2be6c79f0a62733727f1c625cbbdc79cd7af`.

The archive contains `frozen-source.json` (SHA256 `6ed34d67ec78def28b1520883664c5d61dcfa691f9f08c2043959b2acd18035f`), `frozen-source-after.json` (`0839e96655212cc1b5805ce1db8d966b9036d14a9d537ba198e94b3caa11964b`) and `executed-runner.json` (`e0e19a550277614afb33a7144914d4497e7096edfb47ddedaee1a4178a42f681`). All 2,999 source/test/config inventory entries are equal before and after. The root reviewer independently compared those dictionaries before this evidence publication. Generated documentation was omitted from materialization and remains in the original Git commit. The sole additional two-case test is separately hash-pinned by the runner recipe, closure and donor metadata.

This additive evidence publication changes no production code, test selector, workflow, permission, native acceptance or release-control status. The common candidate must preserve the exact adopted producer and typed-backup integration already owned by its existing integrators.
