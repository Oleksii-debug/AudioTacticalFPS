# PR #3695: exact ad81 source and receiver review

## Accepted source evidence

Reviewed `ad81a2a95dba23ef2670dddb977451ffde7a1aeb`, production tree
`1f79adde0e14ef1bded677f71c9cec0da812b732`. Existing source run
`48338394730` completed successfully on Windows (`148425692156`) and Linux
(`148425692663`). Both primary artifacts were independently downloaded, ZIP
hashes matched their GitHub metadata, and exact tested commit/source tree were
checked. Each platform has **21 complete modules / 589 PASS / 0 FAIL / 0 SKIP**.
All 490 recorded production module hashes match the published source; Windows
path separators were normalized for the comparison. Receipt totals equal the
individual strict-runner PASS rows.

| Platform | Artifact | ZIP SHA256 |
|---|---|---|
| Windows | 16303395572 | `9118799fb8403f654afc82c454bb2fd5024d59738f11cd4f6e57638cee599424` |
| Linux | 16301659856 | `f7d096bbd11ab5be9b4dbad568edbae60cbace6be30ee90a171e76fae044e5b6` |

The committed local receipt identifies unpublished local source `992777e...`.
That local commit object was unavailable to this reviewer. Its full 490-module
source map was instead compared directly to ad81 with zero mismatches; its
complete log and receipt also agree on 589 passing cases. Current remote
artifacts independently identify ad81 itself.

## Accepted receiver carry

Independent read-only comparison against receiver `8fe52d6382209c3a750edd42ace96fca48d1f7d3`
and accepted importer `82d1152057278d415594fc4aa48992e95859f357` found no additional
material importer or translation-handoff regression. `providers.py` is
byte-identical across all three, blob
`1e25483926dd4f657c75cd40cbb64be3f8369506`; import preview/publication methods and
the import UI handler retain exact source and AST. The accepted native importer
probe, native-dialog reader, contracts and workflow are unchanged.

The entire outer settings destruction sequence is AST-identical to 8fe:
captured framework ID, matching `EVT_WINDOW_DESTROY`, consume-before-CallAfter,
event propagation and final Destroy. The existing closing-frame, same
LibraryApp/root and selected profile ID/fingerprint checks remain intact.
`task_policy.check(...)` is additive, and the same exact current profile still
reaches `initial_profile`.

## Reviewed correction ready for the single continuation

Local donor `d6688900ad8e7cee502d1b207a4c169464ed7223`, parent exactly ad81, is
accepted as a narrow source correction. Its two production assignments retain
failed explicit mode/account admission across New translation and unchanged
Settings return. Successful deliberate admission clears the refusal as before;
cancel returns before these assignments. No jobs, persistence, schema, native
host or workflow code changes.

The four regression cases exercise both saved remote modes and both refresh
paths. They require no request, job, review, credential read or ledger mutation
after choosing LOCAL_ONLY; a later deliberate remote choice still permits one
exact request after ordinary data consent, with preferences unchanged. Primary
baseline JUnit has four failures, corrected JUnit four passes. The existing
owner's complete affected-module log has **57 PASS / 0 FAIL / 0 SKIP**. This
review inspected those exact source and primary evidence bytes; it did not
execute another test or workflow run. Review: PR comment `7556679071`.

Compose only the two handler insertions if another owner has advanced the same
file. Keep the separately assigned saved-job and physical-root corrections.

This correction was subsequently published as
`f742842d724c4c80d10e022478184050b5153f38`, with the exact donor tree
`7181c2f1fd89a96852ad743da0696b4017550c30`. The remote two-file diff matches the
reviewed delta. Its existing source workflow `48339710867` was still running at
this review; ad81's earlier primary result is not relabeled as f742 execution.

## Accepted saved-job correction ready for composition

Donor `54a463c1bfe00b9e52847e63626caa70180f0b8d`, parent ad81, is independently
accepted for its two-file scope. It retains the original account-B reproduction
and immutable-approval assertion. Historical selection checks the current saved
scope's allowed account and network mode, compares the elected factory's token
to the captured snapshot, and checks the live policy again. Refused history
remains readable with no execution policy; New cannot silently restore it.
Original service authority over immutable approval, changed profiles, moved
libraries and unresolved charges remains intact. Review: `7556763083`.

Primary evidence was read without another execution: original focused JUnit is
one failure before/one pass after; the existing six-module log has 112 passing
cases. A separately executed independent complete new-module receipt has all
four cases passing, zero failures or skips, unchanged source, and log SHA256
`01997436d3fe33a20764f57dc955ab91ad969943517950227f6140fa168cacd5`.
The seven complete reviewed module logs therefore cover 116 passing cases.
Receive this narrow jobs/import delta with f742 and add the entire new module to
the required source workflow. Source acceptance does not assert that this donor
has already been received by the common branch.

Subsequent exact receive is now verified in published
`e7a414bd2ea64ad12db438aca716c97d1578b158`, tree
`c8f990aa9f0eef3419c7d19064ea98f1309551b6`, source tree
`6c205519dad2bf440c1d1272388f1722d92550ef`. The f742 mode/account handlers remain
exact, jobs() is exact54a, and run/new plus the API/importer/core/transfer source
are unchanged. The complete new module is included in the existing selector.
The recorded local source702b receipt and primary log agree on **22 complete
modules / 597 PASS / 0 FAIL / 0 SKIP**; all 490 source hashes match e7a directly.
Log SHA256 is `40434da84822e7b5208f178092991eda013d2eb2f2a2d1667e41d1f8122f6722`.
Existing exact-head remote run `48341774574` was queued at this review. This
paragraph records local primary evidence and exact publication carry, not a
completed new remote result.

## Remaining acceptance boundary

The saved account-B job policy binding is corrected and received in e7a above.
Its strict e271 reproduction
failed, and ad81's `jobs()` AST is identical to that failing source. Same-path
physical-root replacement/restoration is assigned
at `7556350672`; restored remote choices must remain passive pending explicit
review. Existing reviewers also require ordinary save to retain all inactive
historical scope bytes pending all-scope rebind (`7556769364`), and the sole
native recovery helper to consume the new inert snapshot API instead of an
obsolete exception expectation (`7556796948`). The previously reported
Ukrainian capability caption regression also remains recorded.

Actual common Windows EN/UK preferences, defaults, task override and restored
choice review are still pending in the existing native journey. This source
review does not promote those criteria or whole Plan7 to DONE. Original missing
dependency, automatic override, failed-explicit-mode refresh and saved-job
failures retain their original outcomes.

Full identities and verification details are in the adjacent JSON report.
