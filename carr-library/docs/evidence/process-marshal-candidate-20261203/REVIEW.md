# Explicit code-content serialization for the owned NVDA observer

## Candidate and unchanged native boundaries

Selected source: 3ed7236ae010bca135618e339266a57a6138cb45; tree e47abb800c5e1453fc7839b708b7441b3d715e17. The source modifies only the pure evidence helper, passive observer and their complete binding test module relative to 4bfac063d0cc2fc9040c71f0a7f68b8fd3aea37b. Application src and bootstrap remain 9207fb96499aad93f979c244e86d41a4e3c56dd0 and f0122ae5349f55ccf39137ca85961e230bfc2212.

All five ordered live frames, concrete function/code-object/global dictionary identities, selected owners, caret/script/gesture context, retained runtime origin bytes, exact digest equality, focus admission, synth/index/done binding, original packet/WAV accounting and strict owned endpoint absence remain required. No callback or script is replaced. No hash allowlist, omitted next_line check, extended timing or weakened cleanup is introduced.

Each of the three existing code-hash producers now uses explicit marshal format 2. Origin records, active-frame witnesses and nested callback digests carry cpython-marshal-v2, and the consumer requires that exact format. Missing, wrong and mistyped format identities are refused even when the digest strings are unchanged. Actual ready/stopped originals also record implementation, sys.version, the three-component interpreter version, default marshal version and chosen code-hash format/version. Digest comparisons remain within the same admitted native interpreter, with no cross-Python-version equality claim.

## Exact predecessor evidence

The failed original run is 47256231753, job 144784089935, attempt 1, source 4bfac and controller d37f8ce1575a8c0f2b06f319e18e8336b03cfa89. Complete originals are preserved at b0d4202e786a97d825f240bc8dde3d1905561c8b, tree eb7aac4aeeafede34103c0f71e5cc94d8517d2d6, under carr-library/docs/evidence/process-focus-kind-native-20261203/run-47256231753/.

The observed selected queue was row 13, with ordered depths 5,8,10,11,12 and matching actual gesture/reader ownership. Four code hashes agreed; next_line was 48e4a99f26b93f41454644de914650b160ccaef509f9202fdb23be416faeff25 in both origin observations and b0b0f15659fe7266ead4fa67d70f4d50e40787d4352c0396e1a2558e5e11ee54 during the active nested execution. The original binder rejected this difference. The old run remains FAILURE, including its separate endpoint cleanup residue.

The prior receipt did not record the embedded Python runtime version or complete serialized code bytes. This candidate does not retroactively prove the unique cause of that individual difference or reclassify its rejected binding.

## Independently reviewed primary source mechanism

NVDA release commit 4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42:

- .python-versions blob c64ead86097111ff3edbfe9a037fc5370fea0efe declares cpython-3.13.17-windows-x86_64-none. This is exact release-source packaging intent, not a substituted observation of the old embedded runtime.
- pyproject.toml blob cae99101d18dc8afe35762aee15240580edfeb76 limits its Python family to 3.13.
- source/speech/sayAll.py blob e2836df9fb029228e17b57b08cd06f3ac6e7620b, nextLine lines 293–343, creates the nested _onLineReached function and wraps it in CallbackCommand before synchronous speech queue dispatch. Its nested code constant acquires an additional live function reference during that call.

CPython v3.13.17 commit 64e080d38154391ff2d2caa1161c298bb7cd8f30:

- Python/marshal.c blob 1bbce41d65fb1446b16de23d77d068df2fc0835b.
- w_ref at lines 310–356 disables reference encoding for format versions below 3. For newer formats, the one-reference branch and FLAG_REF/reference-table handling can change representation when a nested code object obtains another reference.
- Unicode handling at lines 479–510 uses interning-specific type tags only for versions 3 and later.
- Format 2 retains binary floating-point/complex representation. Format 0 would also avoid references but changes numeric encoding unnecessarily.
- The code-object writer at lines 605–634 still writes code bytes, nested constants, names and locals metadata, argument counts, stack/flags, filename/name/qualified name, first line, line table and exception table. Choosing version 2 changes reference/interning representation, not this complete field inventory.
- The matching 3.11 implementation was separately read at v3.11.9, marshal.c blob 29f3bab60a5fe303db9cf0546e7bb0c89ef62bd2; it has the same relevant version/reference behavior.

Primary source URLs:

- https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/.python-versions
- https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/speech/sayAll.py
- https://github.com/python/cpython/blob/64e080d38154391ff2d2caa1161c298bb7cd8f30/Python/marshal.c

## Complete source contracts and original evidence

The complete source scope becomes 158 methods: 26 process-loopback + 27 endpoint + 27 WASAPI + 24 paired audio + 41 binding + 13 owned-job contracts. All 19 original compiled paths remain required. All 37 prior binding methods remain; 36 method bodies are identical, and one existing expected serialization operand changes from default marshal format to explicit 2.

Four added contracts use ordinary bounded Python code:

1. A statically defined nested callback exists only during a real outer frame. Default serialization changes across that lifetime, while normalized complete version 2 content and code bytes stay equal and return to the original representation after release.
2. The actual five-frame script_context walker observes a real nested-callback fixture with the complete ordered code objects, owners and gesture. Every version 2 hash matches its before-call content while the callback remains live.
3. A dynamically compiled ordinary callback passes through actual OriginFiles.observe and sequence_record. Both origin and callback producers use the same tagged version 2 encoding while retained source-file ownership remains intact.
4. Changed constants, filename, first line and executable content still fail exact binding hash equality. Missing, old, wrong or mistyped format tags in any origin/frame/callback are independently refused.

The source gate retains its existing explicit Windows 3.11.9/Linux 3.11.18 interpreter admission, complete manifests, nineteen compilations, exact source identity before/after and original result framing. No fixture execution has occurred when this proposal is written. The ordinary fixtures must pass under those actual source runtimes before any native publication. The native entrance retains controller 12 and all 190 unchanged prerequisite methods plus existing driver/speaker/signature gates before preparation.

## Publication boundary

Only two literal proposed entrances match in the independently reread 65-workflow inventory: verification/res02-process-marshal-source-20261203 and verification/res02-process-marshal-native-20261203. The other 63 workflow blobs and trigger blocks are unchanged and match neither entrance. The review JSON retains every actual trigger block and SHA.

This donor creates immutable git objects only. No branch, PR, workflow dispatch, native repetition, application build/install, route/privacy/trust change, semantic listening or current-product acceptance has occurred. Root independently reviews the exact donor, publishes source only, examines complete original source outcomes and controls any later native step.
