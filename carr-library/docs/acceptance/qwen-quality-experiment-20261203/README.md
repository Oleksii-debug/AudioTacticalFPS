# Fixed-corpus Qwen quality experiment

This is a diagnostic source branch. It does not change the product, its provider
profile, an installed runtime, or the original model answers. Source checks and
the new native experiment are **NOT_RUN** until the linked workflow executes.

## Exact inputs and selection

The application checkout is `9a3829501a6dfa1d56daaabd8598fb49fe120f52`
(root tree `3b80243aa681698b4c4bcaf3b3106a4e4d4bcfce`). Its Qwen adapter and
source splitter are byte-identical to the original actual 64-case run. The
diagnostic parent retains that run's complete public corpus, raw job log, all
64 unedited answers, and the separate AI row review under
`docs/acceptance/qwen-ef1539-actual64-20261203`.

The 26 fixed pairs consist of all 16 definite semantic errors from that review,
eight controls selected by the documented SHA-256 ranking (four per direction),
and the existing Q023/Q032 English-to-Ukrainian sentinels. The controls were
reserved independently of the targeted error list; their baseline answers were
already observed. They are not described as previously unseen evaluation data.
No case or reference is edited.

## Three arms, one declared change per arm

| Arm | Request |
| --- | --- |
| A | Exact current product greedy request. |
| B | The same prompt and contract, with the official Qwen numeric defaults: temperature 0.7, top-p 0.8, top-k 20, repetition penalty 1.05. |
| C | Original greedy settings, with a faithful target-language system instruction and no irrelevant Russian-language reminder. |

The fixed seed remains 42. HF `repetition_penalty` maps explicitly to native
llama.cpp `repeat_penalty`. B is a test of those numeric settings in b6000,
not an assertion that its sampler implementation equals Transformers. The actual
sampler order, inactive defaults and 64-token repetition window are checked in
every response. The immutable official HF configuration bytes and SHA-256 are
retained before any model download.

All arms retain the original JSON schema, source-data framing, exact prompt
receipt, token limits, EOS requirement, reserved-token refusal and source
identifier checks. Cases rotate the three arm orders deterministically.
There are no automatic retries, answer repairs, prompt examples or case-specific
dictionary corrections.

## Actual execution and evidence

The workflow uses exact Linux CPython 3.11.18 and the existing application's
declared source dependencies. Fifteen source contracts and a fresh real import
preflight execute before any model asset. This is not the installed Windows
dependency profile.

One owned b6000 CPU process uses the same two pinned Q4_K_M shards, context,
thread count, CPU tensor override and request route as the original run. Its
own startup log must prove the exact successful numeric-loopback bind before
model discovery; a responding unrelated process cannot satisfy that check. The
controller limits affinity to two CPUs and address space to 9 GiB. It uses the
actual application DirectTransport and source splitter; it does not create a
TranslationService job. Numeric loopback and normal transport cancellation remain
in force. The process is not represented as an OS egress sandbox.

Every request and response is retained verbatim with hashes. A contract refusal
is recorded for that candidate, never retried or promoted to an accepted
derivative; the other fixed observations still run. A transport, owner-lifetime,
deadline, cleanup or asset-integrity error fails the diagnostic. At completion
the original shards, runtime archive, extracted native files and source checkouts
are rechecked. Only text evidence is uploaded; model files and runtime binaries
are excluded.

A completed 78-observation diagnostic is not a quality PASS. All outputs require
fresh row-level semantic and language review. Any candidate selected from this
experiment must then complete the unchanged full 64-case corpus through the
actual application before quality promotion is considered.
