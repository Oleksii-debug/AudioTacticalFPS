# RES02 shifted-offset fixture correction

The candidate changes one keyword in one existing fixture at exact source
`f9217cfcffeeb334183ad1d571b83bb01010f947`. The original anchor covers
`[0, len(raw)-1)` and retains `raw[:-1]` as its quotation. The negative fixture
now shifts both bounds to `[1, len(raw))`. Its width remains `len(raw)-1`, and
the bounds stay within the source. The unchanged quotation therefore reaches
the existing quotation-mismatch rejection, instead of failing the earlier
anchor-shape validation.

No production file, assertion, decorator, case ID, selector or policy changed.
The exact whole-file inverse removes only `, end=len(raw)`.

| Input | Git blob |
|---|---|
| Original fixture | `079cc2f235548dfd1bf32aff4b8d8238cd261d8a` |
| Qualified fixture | `05080ec153b7458ad17c659a51556246d72b09f5` |
| Unchanged production anchors.py | `873d4e0f0649219055b1cf39bca116aa267b701f` |

## Actual qualification

The same complete module was executed once before and once after the correction
through the unchanged current `scripts/ci_check.py --jobs 2` source route.
The host was Linux CPython 3.12.16 with pytest 9.0.2; each original environment
record lists every installed distribution. The read-only reused environment
includes PDFium 5.13.0 and reportlab 4.4.9. It is not a claim of a fresh Windows
or installed-package result.

| Execution | Cases | Passed | Failed | Errors / skips | Driver exit |
|---|---:|---:|---:|---:|---:|
| Exact f921 baseline | 1,403 | 1,147 | 256 | 0 / 0 | 1 |
| One-keyword correction | 1,403 | 1,403 | 0 | 0 / 0 | 0 |

Both runs have the same ordered 1,403 unique JUnit case IDs. Every one of the
6,130 tracked source inputs was materialized and hashed before and after each
execution. Each run left its inputs unchanged; comparison between runs has
exactly the one fixture change. The original stdout, stderr, JUnit XML,
environment, case rows, complete input maps and execution receipts are retained
under `baseline/` and `fixed/`.

JUnit retention used an external read-only file descriptor while the unmodified
driver performed its normal temporary-directory cleanup. No driver hook or
cleanup bypass was introduced; both temporary directories were empty afterward.

## Original Windows failure and independent review

The retained original Windows run is `47573076132`, job `145840126702`, source
`1f1dc0784e04361150787cefb8edab34b096024f`, artifact `15958654526`. Its ZIP SHA256
is `18358e067856d4aaa3f746a4ab12e62a5d28c0a71eb70714e9c63ef6d070b055`.
The 256 failed shifted-offset IDs are identical in its integrity and reader
cohorts, and match the local baseline. They are one repeated affected population,
not 512 distinct cases. The original Windows runtime and fixture blobs match
the selected f921 inputs. The historical failure remains a failure under its
original source identity; other original source/native outcomes retain their
own scope.

Independent review accepted the exact one-keyword inverse, unchanged assertions
and decorators, bounded geometry, all source maps and the ordered original
case identities. Its report is included under `independent-review/` in the
archive. Source publication is owned by the parent integration task; this
preparation did not create a commit, PR, source-ref change or CI operation.
