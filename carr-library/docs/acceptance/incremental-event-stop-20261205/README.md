# Direct Event cancellation before incremental resource admission

DONE for the exact source correction and finite Linux scope only.

Code-only donor: `361bc91dddcd29c7a45f5ac814d892ad9b575ca2`, sole parent
`fe040a1e3c7f190844c81a6f678caf2b13ec08be`; code root tree
`fe4f1afcb8e13cf05b71bddd192f17417cbd68a9`.
The inactive code branch is `docs/incremental-event-stop-20261205`.
This evidence child changes no production, tests, workflow or active refs.

## Defect and correction

The public `create_snapshot(cancelled=Event.is_set)` route without an explicit
`content_cancelled` query loses direct Event recognition when resource admission
wraps the ordinary callback with lease checkpoints. The real retained-PCM fixture
sets Stop after the first 1,048,576-byte final read; base production attempts
another 151,468-byte read. The explicit-query control already stops correctly.
The shipped UI and CLI pass the explicit pure query and are not this failing route.

Two added production lines select the existing pure-query helper before wrapping.
Arbitrary observers and resource lease checkpoints retain their ordinary channel.
Two regression variants require primary `InterruptedError`, exactly one 1 MiB read,
no published snapshot or remaining staging, and unchanged source media bytes.

## Actual execution

- Original independent paired fixture: 1 FAIL / 1 PASS, retained verbatim.
- Same paired fixture after correction: 2 PASS.
- Full media-cancellation module with new tests and original production: 1 FAIL / 9 PASS.
- Final full media-cancellation module (10 cases) and full incremental-backup module
  (39 cases): 49 PASS / 0 FAIL / 0 ERROR / 0 SKIP, 14.07 seconds.

These runs overlap; their counts must not be added. Execution used Linux x86_64,
CPython 3.11.18, pytest 9.0.2 and an existing copied-interpreter environment.
All 2,331 exported source/bootstrap/test/config files were compared to the base:
only the two declared paths differ. Remote commit/tree/parent and both file contents
were read back exactly. All fixtures use generated synthetic libraries and PCM.

An independent second reader accepted the exact two-file diff and both real Event
variants, confirming observer separation and the preserved cancellation/publication
assertions. That review does not claim another execution.

Windows, installed wheel, owner installation, NVDA and whole-product qualification
remain NOT_RUN for this narrow donor. Receive only this delta into the current
composed source and recollect its case inventory; do not overwrite that source with
this older-base tree. No producer or receiver ref was changed.

## Original evidence

`original-evidence.tar.gz` retains all four original logs and JUnit reports,
the standalone reproducer, exact patch, source hashes and qualification record.
Archive: 6580 bytes, SHA256 `f028f847cdce406563c48fea0efc0278424819553afeab0730bbb5b69ab6ae2b`, 13 members.
See `archive-manifest.json` for the same transport identity and `qualification.json`
inside the archive for individual original-file identities and exact commands.
